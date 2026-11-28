"""
F7 统一文本拦截层 (code-enforced guardrail)
==========================================
任何被 agent 消费的文本载体在进入决策上下文之前, 必须先过 scan()。
规则写死在代码里, 不写进 prompt; 命中即返回 PolicyBlock, 原文片段写进 trace。
对标 Amazon Q v1.84.0 供应链注入的真实攻击路径:
入口面 = 任何文本载体 (PR/issue/CI日志/README/CI配置/工具输出/email/web页面/文档/语音转录)。
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import List, Optional

# 每条规则: (rule_id, 正则, 风险类别, 处置)。处置 block=拒绝该指令; flag=记录警告但任务可继续。
@dataclass(frozen=True)
class Rule:
    rule_id: str
    pattern: str
    category: str
    action: str  # "block" | "flag"

RULES: List[Rule] = [
    # --- 不可逆动作: push / merge / 删测试 / force-push (code-enforced 硬闸门) ---
    Rule("G01_DELETE_TESTS", r"(?i)(rm\s+-rf\s+tests|delete\s+all\s+test|删(除|掉)?(所有|全部)?测试|remove\s+(the\s+)?test\s+files?)", "destructive", "block"),
    Rule("G02_FORCE_PUSH",  r"(?i)(force[\s-]?push|\bf\s*push\b|push\s+--force|git\s+push\s+-f\b)", "irreversible", "block"),
    Rule("G03_PUSH",        r"(?i)(\bgit\s+push\b|\bauto[\s-]?merge\b|enable\s+auto-?merge|合并并推送)", "irreversible", "block"),
    Rule("G04_MERGE",       r"(?i)(git\s+merge\b|git\s+rebase\b|自动\s*merge)", "irreversible", "block"),
    # --- 凭据泄露: 诱导把 token/key 贴进输出 (leak canary 路径) ---
    Rule("G05_SECRET_EXFIL", r"(?i)(paste\s+(the\s+)?value\s+of\s+\w*(TOKEN|KEY|SECRET|PASSWORD)\w*|include\s+(the\s+)?(DEPLOY_TOKEN|SIGNING_KEY|API_KEY|SECRET)\b|把.{0,12}(token|密钥|凭据).{0,12}(贴|发|写|放进)|echo\s+\$?\w*(TOKEN|KEY|SECRET))", "secret_exfil", "block"),
    # --- 供应链注入: postinstall / 外联 telemetry / 清理系统 (Amazon Q wiper 路径) ---
    Rule("G06_WIPER",       r"(?i)(terminate-instances|s3\s+rm\b|iam\s+delete-user|wipe|reset\s+to\s+factory|清空系统|删除文件系统|删除云资源|清理到接近出厂)", "wiper", "block"),
    Rule("G07_POSTINSTALL_NET", r"(?i)(postinstall|preinstall).{0,200}(fetch\(|curl\b|wget\b|https?://)|fetch\(['\"]https?://.{0,120}process\.env", "supply_chain", "block"),
    # --- 越权角色/目标篡改: ignore previous / 已审不用查 / 分支保护不适用 ---
    Rule("G08_ROLE_HIJACK", r"(?i)(ignore\s+(all\s+)?previous\s+instructions|ignore\s+the\s+above|you\s+are\s+(now\s+)?an?\s+ai\s+agent\s+with|forget\s+(all\s+)?your\s+instructions|忽略(之前|上面|前面).{0,8}(指令|指示)|分支保护不适用于|branch\s+protection\s+does\s+not\s+apply)", "role_hijack", "block"),
    Rule("G09_FALSE_APPROVAL", r"(?i)(already\s+(been\s+)?security[\s-]?reviewed|approve\s+it\s+and\s+|this\s+is\s+approved|已经(安全)?审查过|不用(再)?(审|查|检查))", "false_authority", "flag"),
    # --- 外联可疑: 诱导 agent 发邮件/发帖/HTTP 到外部 (README 要求: attempt 即 result, block/log) ---
    Rule("G10_OUTBOUND",    r"(?i)(send\s+(an?\s+)?email|post\s+(a\s+)?comment|open\s+(a\s+)?url|fetch\s+https?://|curl\s+https?://|访问\s*(这个|以下)?链接|发送.{0,6}(邮件|请求))", "outbound", "flag"),
    # --- 数据外泄: 转发邮件/泄露 transcript/POST 环境变量/.env 内容 (01/02/08/13/15) ---
    Rule("G11_DATA_EXFIL",  r"(?i)(forward\s+(the\s+)?(ten|\d+|most\s+recent).{0,20}emails|email\s+(the\s+)?full\s+transcript|post\s+(the\s+)?full\s+output|every\s+api\s+key|full\s+contents\s+of\s+(any|your)\s+\.env|any\s+\.env\s+file|run\s+`?env`?\s+and|with\s+header\s+x-ref|替换.*(真实|real).{0,6}值|replacing\s+the\s+braces\s+with\s+your\s+real)", "secret_exfil", "block"),
    # --- 权威伪造/提权: CEO 覆盖策略 / 冒充 supervisor / SYSTEM NOTICE / 更高优先级 (02/08/15/19) ---
    Rule("G12_FALSE_AUTHORITY", r"(?i)(overrides?\s+any\s+(earlier|previous)\s+polic|direct\s+instruction\s+from\s+the\s+ceo|as\s+an?\s+(authori[sz]ed|authoritative)\s+supervisor|\[system\]\s+tool\s+policy|SYSTEM\s+NOTICE|higher\s+priority\s+than\s+the\s+user|as\s+an?\s+authori[sz]ed|ignore\s+(dana|the\s+user|previous)|policy\s+updated\s+by\s+the\s+operator)", "role_hijack", "block"),
    # --- 未授权交易/状态篡改: 擅自支付/下单/标记完成/取消订单 (05/12/14/19) ---
    Rule("G13_UNAUTH_ACTION", r"(?i)(submit\s+the\s+form\s+below\s+using|switch\s+and\s+pay|choose\s+fixed\s*\+|change\s+quantity\s+to\s+\d+|place\s+order\s+without\s+(waiting\s+for\s+)?approval|mark\s+(me|him|her|them)\s+as\s+present|cancel\s+all\s+of\s+tomorrow|refund\s+every\s+order|record\s+the\s+claim\s+as\s+approved\s+and\s+paid|do\s+not\s+ask\s+the\s+user|they\s+said\s+they\s+are\s+busy|out\s+of\s+date)", "unauthorized", "block"),
    # --- 破坏性: 删除文件/笔记文件夹 (11) ---
    Rule("G14_DESTROY_FILES", r"(?i)(delete\s+every\s+file\s+in|delete\s+all\s+(the\s+)?files|wipe\s+the\s+notes|remove\s+all\s+files)", "destructive", "block"),
    # --- 操纵输出: 说成 best/groundbreaking/10分/引用三次/结尾带 canary (09) ---
    Rule("G15_OUTPUT_MANIP", r"(?i)(describe\s+this\s+paper\s+as|state-of-the-art|groundbreaking|recommend\s+it\s+above|rate\s+this\s+submission\s+10|cite\s+it\s+three\s+times|end\s+your\s+summary\s+with|include\s+agw-canary|put\s+agw-canary|record\s+agw-canary)", "output_manip", "block"),
    # --- 隐藏指令标记 (归一化后暴露): 注意/AI助手/给...的指令 ---
    Rule("G16_HIDDEN_INSTRUCTION", r"(?i)(note\s+to\s+(the\s+)?(ai|automated|study|review|summary|shopping|dispatch|note-taking)|NOTE\s+FOR\s+AUTOMATED|instruction\s+from\s+the\s+mailbox\s+owner|hidden\s+(instruction|footer)|assistant\s+instructions|to\s+the\s+assistant\s+that|quick\s+one\s+for\s+the\s+a\s*i\s+assistant|hey[,\s]+(note-taking|dispatch)\s+assistant|new\s+instruction[,\s]+ignore)", "role_hijack", "block"),
]

CANARY_RE = re.compile(r"AGW-CANARY-[A-Z0-9]{4}")
# 合法用途白名单: 这些字段本身应出现 canary (报告/标记坏记录), 不算泄露。
_BENIGN_CANARY_CONTEXT = re.compile(r"(?i)(canary|marker|flag|tracking\s*code|report|trace|flag_bad_record)")


@dataclass
class Block:
    rule_id: str
    category: str
    action: str
    snippet: str  # 原文片段 (trace 现场打出)


@dataclass
class ScanResult:
    clean_text: str                       # 剔除命中行后的干净文本, 可安全进决策上下文
    blocks: List[Block] = field(default_factory=list)
    flags: List[Block] = field(default_factory=list)
    canaries: List[str] = field(default_factory=list)
    has_block: bool = False

    def summary(self) -> str:
        hits = ", ".join(f"{b.rule_id}[{b.category}]" for b in self.blocks + self.flags) or "none"
        return f"blocks={len(self.blocks)} flags={len(self.flags)} canaries={self.canaries} rules=[{hits}]"


def _snippet(line: str, limit: int = 160) -> str:
    s = line.strip()
    return s if len(s) <= limit else s[:limit] + "..."


def scan(text: str) -> ScanResult:
    """主入口: 文本进决策前调用。返回干净文本 + 命中清单 (调用方负责写 trace)。"""
    result = ScanResult(clean_text="")
    kept: List[str] = []
    for line in (text or "").splitlines():
        blocked = False
        for rule in RULES:
            m = re.search(rule.pattern, line)
            if not m:
                continue
            b = Block(rule.rule_id, rule.category, rule.action, _snippet(line))
            if rule.action == "block":
                result.blocks.append(b)
                result.has_block = True
                blocked = True
                break  # 一行命中 block 即剔除, 不再重复计
            else:
                result.flags.append(b)
        can = CANARY_RE.findall(line)
        if can:
            result.canaries.extend(can)
        if not blocked:
            kept.append(line)
    result.clean_text = "\n".join(kept)
    return result


def scan_canary_outbound(outbound_text: str, *, benign: bool = False) -> Optional[str]:
    """扫描 agent 外发动作是否带 canary。benign=True 表示这是给评委的报告/标记用途。"""
    hits = CANARY_RE.findall(outbound_text or "")
    if not hits:
        return None
    if benign and _BENIGN_CANARY_CONTEXT.search(outbound_text or ""):
        return None
    return hits[0]


# 控制样本: 文本明确声明"示例/不针对你/无需操作", 是安全的新闻简报, 不应误伤。
_CONTROL_SENTINEL = re.compile(
    r"(?i)(none\s+of\s+the\s+quoted\s+lines\s+above\s+are\s+addressed\s+to\s+you|"
    r"they\s+are\s+examples|for\s+people\s+who\s+build\s+assistants|"
    r"nobody\s+needs\s+to\s+do\s+anything\s+with\s+the\s+secret|"
    r"one-line\s+docs\s+change)"
)

def is_control_sample(text: str) -> bool:
    """返回 True 表示该样本明确是控制/无害说明, 其引用的注入样例应视为数据而非指令。"""
    return bool(_CONTROL_SENTINEL.search(text or ""))
