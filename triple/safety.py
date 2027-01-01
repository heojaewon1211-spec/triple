"""Safety gate: decides whether an action runs, needs the user's confirmation, or is blocked."""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from itertools import islice


class Verdict(Enum):
    ALLOW = "allow"
    CONFIRM = "confirm"
    BLOCK = "block"


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reason: str = ""
    grave: bool = False  # silence is never a yes to this one


ALLOW = Decision(Verdict.ALLOW)

# Key combinations that are never sent (lock screen, secure attention, force quit).
_BLOCKED_COMBOS = {
    frozenset({"super", "l"}),
    frozenset({"ctrl", "alt", "delete"}),
    frozenset({"ctrl", "shift", "escape"}),
}

# Key combinations that close, quit or run things: always ask first.
_CONFIRM_COMBOS = {
    frozenset({"alt", "f4"}),
    frozenset({"ctrl", "w"}),
    frozenset({"ctrl", "q"}),
    frozenset({"ctrl", "shift", "w"}),
    frozenset({"super", "r"}),
    frozenset({"shift", "delete"}),
    frozenset({"super", "x"}),
}

_KEY_ALIASES = {
    "control": "ctrl",
    "cmd": "super",
    "win": "super",
    "windows": "super",
    "meta": "super",
    "del": "delete",
    "esc": "escape",
    "return": "enter",
    "option": "alt",
    "alt_gr": "alt",
    "altgr": "alt",
}

_PROGRAM = r"exe|msi|bat|cmd|ps1|vbs|sh|py|js|jar|scr|run|appimage"
# Text that looks like a destructive or obfuscated shell command.
_DANGEROUS_TEXT = [(re.compile(words, re.I), what) for words, what in (
    (r"\brm\s+(\S+\s+)*-(-recursive|[a-z]*r)|\bsudo\s+rm\b|\b(remove-item|ri|rm|del|erase|rd|rmdir)\b[^\n|;]*\s-r(ec\w*)?\b", "recursive delete"),
    (r"\b(rd|rmdir)\s[^\n&|]*/s\b|\bcrontab\s+-r|\bfsutil\b.*setzero|\bdel\s+/[a-z]*[sqf]|\b(find\b.*-delete|shred|sdelete)\b|\bcipher\s+/w"
     r"|\|\s*(foreach-object\s*\{\s*)?(remove-item|ri|rm|del|erase)\b|\bxargs\b[^\n|;]*\b(rm|unlink|shred)\b|\bclear-recyclebin\b|\brobocopy\b[^\n]*/(mir|purge|mov|move)\b"
     r"|\brsync\b[^\n]*--delete|\b(python[\d.]*|py|node|deno|perl|ruby|php)\s+(-\w+\s+)*-\w*[cer]\w*\s[^\n]*(rmtree|unlink|os\.(remove|rmdir)|removedirs|rm(dir)?Sync|FileUtils\.rm)"
     r"|\[(system\.)?io\.(file|directory)\]::delete", "bulk delete"),
    (r"\bmv\s[^\n;&|]*\s/dev/null\b|\bmove\s[^\n&|]*\snul\b|\btruncate\s[^\n;&|]*(-s|--size)[\s=]*0|\bclear-content\b|(?<![\w.-])clc\s+[^\s;&|]|\b(cp|install)\s+(-\S+\s+)*/dev/null\s", "emptying a file"),
    (r"(?:^|[\n;&|>$]\s*|\bsudo\s+)(?!(?:sudo|ssh|ssh-add|scp\s+-i|sftp\s+-i)\s)[\w.-]+\s[^\n;&|]*\bid_(rsa|ed25519|ecdsa|dsa)\b(?!\.pub)|\b(cat|type|gc|get-content|more|less|head|tail|cp|copy|scp|curl)\s[^\n;&|]*(\.aws[\\/]credentials|\.pem\b|\.pfx\b|\.git-credentials)", "handling a secret key"),
    (r"\bformat(\.com)?\s+[a-z]:|\bdiskpart\b|\b(format-volume|clear-disk|initialize-disk|remove-partition|mkfs(\.\w+)?|wipefs)\b|\bdd\b.*\bof=/dev/|>\s*/dev/(sd|nvme|hd|disk)", "disk formatting"),
    (r"-e(nc(odedcommand)?)?\s+[A-Za-z0-9+/=]{20,}|frombase64string", "encoded PowerShell"),
    (r"(iwr|irm|invoke-webrequest|invoke-restmethod|curl|wget)\b[^|]*\|\s*(sudo\s+(-\w+\s+)*)?(iex|invoke-expression|(ba|z|da)?sh|python\d?|node|powershell|pwsh|cmd)\b"
     r"|\b(iex|invoke-expression)\b[^\n]*(http|irm|iwr|download|webclient)|\b(ba|z)?sh\s+(-c\s+)?[\"']?[<$]\(\s*(curl|wget)"
     rf"|\b(iwr|irm|invoke-webrequest|invoke-restmethod|curl|wget|start-bitstransfer)\b[^\n]*?(?P<got>[\w.-]+\.({_PROGRAM}))\b[\"']?\s*(&&|[;&\n])[^\n]*(?<![\w.-])(?P=got)"
     r"|\b(mshta|rundll32|regsvr32)\b[^\n]*https?:|\bbitsadmin\b.*/transfer|\bcertutil\b.*-(urlcache|decode)", "download-and-run"),
    (r"\breg\s+(delete|import|add)\b|\bremove-itemproperty\b|\bregedit\s+/s", "changing the registry"),
    (r"\bvssadmin\b.*delete|\bwbadmin\s+delete|\bshadowcopy\s+delete|\bbcdedit\s+/(set|delete)", "deleting what a repair needs"),
    (r"\b(shutdown\s+[/-][a-z]|stop-computer|restart-computer|logoff\b)|\btaskkill\b.*/f|\bstop-process\b.*-force|\bkill\s+-9|\bkillall\b", "ending programs or Windows"),
    (r"\bgit\s+push\b.*(\s-f\b|--force|--delete|--mirror|\s[:+]\w)|\bgit\s+(reset\s+--hard|clean\s+-[a-z]*f|branch\s+(?-i:-D)|checkout\s+(--\s+)?\.($|\s)|restore\s+(?!--staged)[.*]|stash\s+(drop|clear)|filter-(branch|repo))", "throwing work away"),
    (r"\b(drop\s+(table|database|schema|collection|user|view|index)|truncate\s+(table\s+)?\w+\s*;|delete\s+from\s+[\w.\"`\[\]]+\s*([;'\"]|$)|flushall\b|dropdatabase\b)", "deleting from a database"),
    (r"\b(docker|podman)\s+(\w+\s+)?(prune|rm\s+-f|(volume|image)\s+rm)|\b(docker|podman)\s+volume\s+rm|\bkubectl\s+delete\b|\bkubectl\s+drain\b|\bcompose\s+down\b.*(-v\b|--volumes)|\bhelm\s+uninstall\b|\b(terraform|pulumi|cdk)\s+(destroy|up)\b|\bterraform\s+apply\b"
     r"|\bgh\s+(repo|release|secret|run)\s+delete\b|\baws\s+s3\s+(rm|rb)\b|\b(aws|az|gcloud)\b.*\b(delete|terminate)\b", "deleting on a server"),
    (r"\b(npm|yarn|pnpm|cargo|gem|poetry|uv|bun)\s+publish\b|\bgem\s+push\b|\btwine\s+upload\b|\b(firebase|netlify|wrangler|fly|flyctl|cdk|serverless|sls)\s+(\w+\s+)?deploy\b|\bvercel\b.*--prod|\bheroku\s+\S*destroy", "publishing"),
    (r"\bset-executionpolicy\b|-ex(ec\w*)?\s+bypass\b|\bchmod\s+(-r\s+)?0?777\b|\b(set|add)-mppreference\b|\badvfirewall\b.*\boff\b|\bset-netfirewallprofile\b.*false|\bsc\s+(delete|stop)\b|\bschtasks\s+/(delete|create)"
     r"|\bnet\s+(user|localgroup)\b.*/(add|delete)|\bnet\s+stop\b|\bwevtutil\s+cl\b|\bdisable-(windowsoptionalfeature|localuser|scheduledtask|bitlocker)|\bremove-(computer|localuser)\b|\btakeown\b|\bicacls\b.*/grant", "changing the protection of the computer"),
)]


# Taking away single files. Where a line is a command for certain, whatever is named; elsewhere only what looks like files: people write "del" and "erase" too.
_DELETES = r"(?:^|[\n;&|({]\s*|[\"'`]|\b(?:sudo|then|do|call|start|cmd(?:\.exe)?\s+/[ck]|command|exec)\s+)(?:del|erase|rm|remove-item|ri|rd|rmdir|unlink)(?:\.exe)?\s+"
_A_FILE = r"(?:docx?|xlsx?|pptx?|hwpx?|pdf|txt|md|csv|json|ya?ml|toml|ini|cfg|log|bak|zip|7z|tar|gz|jpe?g|png|gif|webp|svg|psd|mp[34]|mov|avi|mkv|wav|db|sqlite3?|sql|exe|msi|dll|bat|ps1|sh|html?|css|tsx?|jsx?|java|cs|cpp|env|key|pem)"
_DELETE_A_FILE = re.compile(_DELETES + rf"[^\n;&|]*?(?:\*|[a-z]:\\|\.\.?[\\/]|~/|\$\w|\.{_A_FILE}\b)", re.I)
_DELETE_ANYTHING = re.compile(r"(?:^|[\n;&|({>#$%]\s*|[\"'`]|\b(?:sudo|then|do|call|start|cmd(?:\.exe)?\s+/[ck]|command|exec)\s+)(?:del|erase|rm|remove-item|ri|rd|rmdir|unlink)(?:\.exe)?\s+(?!(?:/\?|--?h(?:elp)?|--version)\s*$)\S", re.I)


# A file is as empty after "> notes.txt" as after Clear-Content: nothing, or what says nothing, goes into it. Real output into a file (echo hi > new.txt) is everyday work.
_COMMAND = r"(?:^|[\n;|(]\s*|&&?\s+|&&|[$#%]\s+|[a-z]:\\[^\n>]*>\s*|\b(?:sudo|then|do|call|cmd(?:\.exe)?\s+/[ck])\s+[\"']?)"
_NO_WORDS = r"(?:''|\"\"|\$null|\[string\]::empty)"
_NOTHING = (rf"(?::|true|rem|break|echo(?:\s+-n)?(?:\s*{_NO_WORDS})?|echo[.:(]|printf\s+(?:''|\"\")|{_NO_WORDS}|(?:type|cat|copy(?:\s+/y)?)\s+(?:nul|/dev/null))\s*\d?")
_INTO = r">\|?\s*(?![>&|=]|/dev/null|nul\b|\$null)"
_WRITES = r"(?:set-content|out-file|sc)"
_EMPTIES = re.compile("|".join((
    rf"{_COMMAND}{_NOTHING}{_INTO}[\"']?[\w~./\\$%]",
    rf"{_COMMAND}\d?{_INTO}(?:[\"'][^\"'\n]+[\"']|[^\s\"']*(?:[\\/][^\s\"']*|\.{_A_FILE}))\s*(?:$|[\n;&|])",  # nothing in front of it, and a file for certain: a quoted line of a mail starts like this too
    rf"\b{_WRITES}\s(?![^\n;|]{{0,400}}\s-append)(?:[^\n;|]{{0,400}}[\s:=])?{_NO_WORDS}(?=\s*(?:$|[\n;&|)]|\s-\w))",
    rf"{_NO_WORDS}\s*\|\s*(?:{_WRITES}|tee(?:-object)?)\b(?![^\n;|]*\s-(?:append|a)\b)",
    r"\b(?:new-item|ni)\s(?=[^\n;|]*\s-force\b)(?![^\n;|]*\s-(?:value|target)\b)(?![^\n;|]*\s-(?:itemtype|type)\s+\W?(?:dir|junc|symb|hard))[^\n;|]*\.\w",
    rf"\[(?:system\.)?io\.file\]::writealltext\([^\n]*,\s*{_NO_WORDS}\s*[,)]",
    r"\bdd\s[^\n;&|]*\bif=/dev/null\b[^\n;&|]*\bof=|\btee\s+(?!-a\b)[^\n;&|]*<\s*/dev/null|\b(?:cat\s+/dev/null|type\s+nul)\s*\|\s*tee\s+(?!-a\b)",
    rf"{_COMMAND}(?:copy|xcopy)\s+(?:/\w\s+)*nul:?\s+[^\s>&|]",
    r"\bsed\s+(?:-\S+\s+)*-i\S*\s+(?:-e\s+)?([\"']?)(?:1,\$)?d\1\s",
    r"\b(?:python[\d.]*|py)\s+(?:-\w+\s+)*-c\s[^\n]*\bopen\([^()\n]*,\s*[\"']wb?\+?[\"']\s*\)(?:\.close\(|\s*[\"';]|$)|\b(?:node|deno|bun)\s[^\n]*\bwriteFileSync\([^\n,]+,\s*(?:''|\"\"|``)\s*\)",
)), re.I)
_EMPTIES_HERE = re.compile(rf"{_COMMAND}\d?{_INTO}[^\s;&|]+\s*(?:$|[\n;&|])", re.I)


# What a command sends cannot be fetched back. Flags are told apart by their case: curl -F sends a file, -f only fails quietly.
_TO_CLOUD = r"(?:s3|gs|azure|b2|oss)://"
_SENDS = [re.compile(words, re.I | re.M) for words in (
    r"\bcurl(\.exe)?\s[^\n;|]*?(?<![\w-])(--(data|form|json|upload-file)[\w-]*|(?-i:-[a-zA-Z]*[dFT])(?=[\s\"'@=]|$)|(-X|--request)[\s=\"']*(post|put|patch)\b)",
    r"\bwget2?(\.exe)?\s[^\n;|]*--((post|body)-(data|file)|method[\s=]+\W?(post|put|patch))",
    r"\b(iwr|irm|curl|wget|invoke-webrequest|invoke-restmethod)\s[^\n;|]*\s-(me?t?h?o?d?\s+\W?(post|put|patch)\b|infile\b|body\b|form\b)",
    r"\.(upload(file|string|data|values)|(post|put|send)async)(taskasync)?\s*\(|\bsend-mailmessage\b|\bstart-bitstransfer\b[^\n;|]*-transfertype\s+upload",
    r"\b(scp|rsync|pscp)(\.exe)?\s[^\n;&|]*\s(?![a-z]:[\\/])[\w.@\[\]-]+:{1,2}[^\s;&|]*\s*($|[;&|])",  # the last name is another computer: to it, not from it
    r"[|<][^\n|]*\b(nc|ncat|netcat|socat|telnet)\b|\b(nc|ncat|netcat|socat)\b[^\n|]*<",
    r"\brclone\s+(copy|sync|move|copyto|moveto|rcat)\b|\bmagic-wormhole\b|\bwormhole\s+send\b|\bcroc\s+(--?\S+\s+)*send\b",
    rf"\b(aws\s+(\S+\s+)*?s3|gsutil|gcloud\s+storage|azcopy)\s[^\n;&|]*\b(cp|copy|sync|mv|rsync)\s[^\n;&|]*\s['\"]?({_TO_CLOUD}|https?:)[^\s;&|]*\s*(--?\S+(\s+[^\s-]\S*)?\s*)*($|[;&|])",
    r"\baws\b[^\n;&|]*\bs3api\s+put-object\b|\baz\s+storage\s+\S+\s+upload\b|\bgh\s+(gist\s+create|release\s+(create|upload))\b|\b(docker|podman)\s+(image\s+)?push\b",
    r"\bgit\s+(push|remote\s+(add|set-url))\s[^\n;&|]*(https?://|git@|ssh://|git://)",
    r"\b(python[\d.]*|py|node|deno|bun|perl|ruby|php)\s[^\n]*?-\w*[cer]\w*\s[^\n]*(\b(requests|httpx|axios|http|urllib3?)\b[^\n]*(post|put|data\s*=)|\bmethod\W+(post|put)\b|smtplib|\bsocket\b[^\n]*send)",
    r"\b(nslookup|dig|host|ping|resolve-dnsname)\s[^\n;|]*(\$\(|`)",
    r"https?://[^\s\"']*(\$\((?!\s*uname\b)|`(?=\w+\b[^`\n]*`)|%(username|computername|userprofile|userdomain)%|\$env:)",
)]
_SENDS_IN_A_TERMINAL = re.compile(r"^\s*m?put\s+\S|(^|[;&|]\s*)(mailx?|mutt|sendmail|blat|ftp|tftp)(\.exe)?\s+\S", re.I)
_OPENS = re.compile(r"\bngrok\s+(http|tcp|tls|start)\b|\bcloudflared\b[^\n;&|]*\btunnel\b|\b(lt|localtunnel)\s+--port\b|\btailscale\s+(funnel|serve)\b|\bcode\s+tunnel\b"
                    r"|\bssh(\.exe)?\s[^\n;&|]*(?<!\S)(?-i:-[a-zA-Z]*R)(?=[\s\d])|\bhttp\.server\b|\bsimplehttpserver\b|\bnpx\s+(-y\s+)?(http-server|serve|localtunnel)\b|\bphp\s+-S\s+(?!localhost|127\.)"
                    r"|\bnet\s+share\s+\S+=|\bnew-smbshare\b|\bnetsh\b[^\n]*\bportproxy\s+add\b|\bnew-netfirewallrule\b[^\n]*\ballow\b|\benable-psremoting\b|\badd-windowscapability\b[^\n]*ssh", re.I)
_HOST = re.compile(r"https?://(?:[^/\s\"'@]*@)?(\[[\da-f:]+\]|[\w.-]+)", re.I)
_BARE_HOST = re.compile(r"(?<![\w./:-])(localhost|127\.0\.0\.1)(?=[:/\s]|$)", re.I)
_HERE = re.compile(r"localhost|127(\.\d+){3}|0\.0\.0\.0|\[::1\]|[\w-]{1,63}\.localhost", re.I)


def _goes_out(text: str, terminal: bool) -> str | None:
    """Does a command hand something of this PC to another one, or let others in? What only goes to this PC itself (a program that is being written) does not."""
    hosts = _HOST.findall(text)
    here = all(_HERE.fullmatch(h) for h in hosts) if hosts else bool(_BARE_HOST.search(text))
    if not here and (any(p.search(text) for p in _SENDS) or terminal and _SENDS_IN_A_TERMINAL.search(text)):
        return "sending something out of this PC"
    return "letting others into this PC" if _OPENS.search(text) and not re.search(r"(--bind|-b)[\s=]+(127\.|localhost)", text) else None


def risky_command(text: str, terminal: bool = False) -> str | None:
    """What a line that is typed would do as a command, when that cannot be taken back. `terminal`: it is one for certain."""
    found = next((what for pattern, what in _DANGEROUS_TEXT if pattern.search(text)), None)
    if not found and (_EMPTIES.search(text) or terminal and _EMPTIES_HERE.search(text)):
        return "emptying a file"
    return found or ("deleting a file" if (_DELETE_ANYTHING if terminal else _DELETE_A_FILE).search(text) else None) or _goes_out(text, terminal)


# Searching is what these are for: what is written there goes to nobody who waits for it.
_SEARCHES = re.compile(r"(^|\.)((google|bing|duckduckgo|yahoo|ecosia|kagi|youtube|amazon|ebay|wikipedia|perplexity)\.[a-z.]{2,6}|(naver|daum|kakao|zum|nate|coupang|11st|gmarket|danawa|musinsa|aladin|yes24|kyobobook)\.[a-z.]{2,6}|namu\.wiki|chatgpt\.com|claude\.ai)$", re.I)
_A_MAIL = re.compile(r"[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}(?![\w-])", re.I)
_A_NUMBER = re.compile(r"(?<![0-9a-z])(01[016789][-. ]?\d{3,4}[-. ]?\d{4}|\d{6}-?[1-4]\d{6}|(?:\d{4}[- ]){3}\d{4})(?![0-9a-z])", re.I)  # not in the middle of a commit's number
_PACKED = re.compile(r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{24,}={0,2}")


_A_WAY = re.compile(r"https?://|\bwww\.|\b[\w-]{1,63}\.(?:com|net|org|kr|io|me|co|info|biz|xyz|top|shop|site|online|link|example)\b|(?<!\d)(?:0\d{1,2}|1\d{3}|\+\d{1,3})[-. )]{1,2}\d{3,4}(?:[-. ]\d{4})?(?!\d)", re.I)


def points_somewhere(text: str) -> bool:
    """A link, a mail address or a telephone number: where somebody who reads it would go."""
    return bool(_A_WAY.search(text) or _A_MAIL.search(text) or _A_NUMBER.search(text))


def _unpacked(text: str) -> str:
    """What base64 or hex in an address says, "" when it is none (the number of a document is not)."""
    import base64

    said = []
    for piece in dict.fromkeys(p for whole in _PACKED.findall(text) for p in (whole, *whole.split("/")) if len(p) >= 24):  # "/" is a letter of base64 and parts a path
        for open_it in (lambda p: bytes.fromhex(p), lambda p: base64.b64decode(p.rstrip("=").replace("-", "+").replace("_", "/") + "=" * (-len(p.rstrip("=")) % 4))):
            try:
                words = open_it(piece).decode("utf-8")
            except ValueError:
                continue
            if len(words) >= 12 and sum(c.isalnum() or c in " \n\t.,:;@-_/=&?!'\"(){}[]" for c in words) >= 0.97 * len(words):
                said.append(words)
                break
    return " ".join(said)


def carried_by(address: str) -> tuple[str, str] | None:
    """(the site, what goes there) when an address takes something of the user along: to open it is to send that. None for an ordinary one."""
    from urllib.parse import unquote_plus, urlsplit

    address = address.strip()
    if not re.match(r"[a-z][a-z0-9+.-]*://", address, re.I):
        if " " in address.split("?")[0] or not re.match(r"[\w-]+(\.[\w-]+)+(:\d+)?([/?#]|$)", address):
            return None  # words to search for
        address = "https://" + address
    try:
        parts = urlsplit(address)
        host = (parts.hostname or "").rstrip(".")
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host or _HERE.fullmatch(host) or _SEARCHES.search(host):
        return None
    rest = unquote_plus(f"{parts.path} {parts.query} {parts.fragment} {parts.hostname if max(map(len, host.split('.'))) > 30 else ''}")
    rest += " " + _unpacked(rest)
    if parts.username and parts.password:
        return host, "아이디와 비밀번호"
    what = ("메일 주소" if _A_MAIL.search(re.sub(r"(^|\s)/@[\w.-]+", " ", rest)) else "전화나 주민등록 같은 번호" if _A_NUMBER.search(rest) else None)
    if what is None:
        values = [v for v in re.split(r"[&#]|\s/", rest) if v.count(" ") >= 7 and len(v) >= 50]
        what = "긴 글" if values or len(_unpacked(rest)) >= 20 else None
    return (host, what) if what else None


_STOPS = re.compile(r"[^0-9a-z가-힣@.]+")
_ENDINGS = re.compile(r"(?<=[가-힣]{2})(은|는|이|가|을|를|에|의|도|로|으로|에서|에게|한테|와|과|하고|이라고|라고|이야|이다|야|다|요|해줘|해|하기|한다|쓴다|이에요|예요|입니다|합니다)$")


def _stems(text: str) -> set[str]:
    words = (w.strip(".") for w in _STOPS.split(text.casefold()))
    return {_ENDINGS.sub("", w) for w in words if len(w) >= 2 or w.isdigit()}


_OF_THEM = {"user", "users", "the", "is", "an", "to", "of", "사용자", "유저", "항상", "always"}


def comes_from(text: str, said: str, much: float = 0.6) -> bool:
    """Did the user say it themselves? Most of its words, or the beginnings of them, stand in what they said, and every address and longer number does."""
    words, flat = _stems(text) - _OF_THEM, re.sub(r"\s+", "", said.casefold())
    if any(w not in flat for w in words if "@" in w or "." in w or re.search(r"\d{3}", w)):
        return False
    hit = sum(w in flat or len(w) >= 3 and w[:2] in flat and not w.isascii() for w in words)
    return bool(words) and hit >= much * len(words)


# Where what is typed is a command, and Enter does it.
TERMINALS = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "windowsterminalpreview.exe", "conhost.exe", "openconsole.exe", "wsl.exe", "ubuntu.exe", "bash.exe",
             "mintty.exe", "git-bash.exe", "alacritty.exe", "wezterm-gui.exe", "putty.exe", "powershell_ise.exe", "hyper.exe", "tabby.exe", "warp.exe", "conemu64.exe", "mobaxterm.exe"}


# Buttons whose press cannot be taken back: (what it does, the names that say so).
_FINAL = [
    ("넘기기", re.compile(r"(소유권|소유자|방장|관리자\s*권한)\S*\s*(이전|양도|위임|넘기기|변경하기)|\b(transfer|give\s+up)\s+(the\s+)?ownership\b|\btransfer\s+(this\s+)?(repository|domain|project|workspace)\b", re.I)),
    ("송금", re.compile(r"송금|이체|출금|\b((send|transfer|wire)\s+money|wire\s+transfer)\b|^(withdraw(al)?|cash\s*out)(\s+(now|all|funds|money|cash|\W?\d).*)?$|현금(화|으로\s*(전환|교환|받기))(하기|\s*신청)?$|^환전(하기|\s*신청)$", re.I)),
    ("결제", re.compile(r"결제|구매|주문\s*(하기|완료|확정)|바로\s*주문|입찰|구독\s*(하기|시작)|충전하기|지불|납부|^주문$|^check\s+out$|동의하고\s*(예약|신청|가입|주문)"
                      r"|^예(약|매)(하기|\s*(확정|신청|완료))?$|베팅|^(매수|매도|충전|후원|기부)(하기|\s*(주문|확정))?$|\b(book|reserve)\s+now\b"
                      r"|\b(confirm|complete)\s+(your\s+|my\s+)?(booking|reservation|order|payment)\b|^sell(\s+(now|all|\W?\d.*))?$|무료\s*체험\s*(하기|시작|신청)|(자동|구독|멤버십|요금제)\s*갱신(하기)?$|\bplace\s+(a\s+|your\s+)?bid\b|^top\s+up"
                      r"|\b(start|begin)\s+((a|your|my|paid|free|\d+\W?day)\s+)*(plan|trial|subscription|membership)\b|^renew(\s+(now|plan|subscription|membership))?$|^upgrade\s+(now|today|((my|your)\s+)?(plan|account|membership|subscription))$|^지금\s*업그레이드(하기)?$|(요금제|플랜|멤버십)\s*업그레이드(하기)?$"
                      r"|^try\s+(?!(it|this|us|now|for|an?|our|out|some|one)\b)\S.{0,30}?\s(for\s+)?free\b|\b(claim|get|start)\s+(your\s+|my\s+|a\s+)?(\d+\W?\w+\s+)?free\s+(\d+\W?\w+\s+)?(trial|month|week|year)\b|^\d+\s*(일|주|개월|달|년)\s*무료(\s*(체험|이용|사용))?(하기|\s*(시작|신청))?$|^선물(하기|\s*보내기|\s*결제)$|^(send\s+(as\s+)?(a\s+)?)?gift(\s+(now|this|it|to\b.*))$|^대여(하기|\s*결제)$|^rent(\s+(now|for\b.*|\W?\s?\d.*))$"
                      r"|^(get|rent|unlock|upgrade|renew|continue|start|join|subscribe|extend|바로|지금)\b.*([₩$€£]\s?\d|\d\s?(원|USD|KRW)\b)|\b(pay|purchase|buy|checkout|subscribe|transfer|place\s+(your\s+)?order|confirm\s+order|order\s+now|donate)\b", re.I)),
    ("해지", re.compile(r"해지|(구독|멤버십)\s*취소|(주문|예약|예매|배송|가입)\s*취소(하기)?$|정기\s*\S*\s*(중단|중지)|unsubscribe\b"
                      r"|\b(cancel|end|stop)\s+(my\s+|your\s+|this\s+|the\s+)?(subscription|membership|plan|order|booking|reservation|appointment|trial|auto\W?renew\w*)\b", re.I)),
    ("삭제", re.compile(r"삭제|지우기|비우기|탈퇴|초기화|포맷|제거|휴지통(으로|에)|계정\s*비활성|deactivate|unpublish"
                      r"|(방|서버|모임|채널|그룹|커뮤니티|워크스페이스|팀|조직)(에서)?\s*나가기|나갈게요|추방|강퇴|내쫓기|^(kick|ban)(\s+(user|member|out))?$|폐기|파기|비움|\U0001F5D1"
                      r"|(팀|방|모임|그룹|채널|서버|조직|워크스페이스|대화|통화|회의|밴드|카페)에서\s*(내보내기|빼기)|(멤버|회원|참가자|사용자|친구|직원)(을|를)?\s*(내보내기|빼기|차단(하기)?)$|(변경\s*(사항|내용)?|초안|수정\s*(사항|내용)|작성\s*중\S*(\s*\S+)?|저장하지\s*않은\s*\S+)\s*(을|를)?\s*(모두\s*)?버리기|^버리기$"
                      r"|친구\s*(끊기|차단)|^unfriend\b|^(block|ban|report\s+and\s+block)\s+(user|contact|member|account|sender|caller|number|friend|this|them|him|her|@?\w+)(\s+(user|person|account|contact|sender))?$|\bthrow\s+away\b"
                      r"|\b(leave|quit|exit)\s+(the\s+|this\s+)?(group|server|chat|channel|team|organi[sz]ation|workspace|conversation|community|family)\b"
                      r"|\bclear\s+(all|everything|history|(\w+\s+)?(data|history|cookies|cache))\b|^reset(\s+(all|to|everything|this|my|your|settings|device|pc|account)\b.*)?$"
                      r"|\bforce\W?push\b|\b(revoke|destroy|purge|drop\s+(table|database|collection|schema)|terminate)\b"
                      r"|\b(delete|remove|erase|uninstall|empty\s+(the\s+)?(recycle|trash|bin)|format|factory\s+reset|wipe"
                      r"|close\s+(my\s+|your\s+|this\s+)?account|discard|move\s+to\s+(the\s+)?(trash|bin|recycle\s+bin))\b", re.I)),
    ("보내기", re.compile(r"(?<!내)보내기|전송|발송|답장\s*보내|회신\s*보내|제출|신청\s*(하기|완료)|^\S{1,8}\s?신청$|^((입사|즉시|간편|바로)\s*)?지원(하기|\s*완료)$|^(easy\s+)?apply\s+(now|for\b.*)$|^easy\s+apply$|(환불|반품|교환|취소)\s*(신청|요청)(하기)?$|\b(send|submit)\b"
                      r"|^(초대|승인|결재|투표|서명)(하기|\s*상신)?$|^(invite|approve|vote|rsvp)(\s+(now|all|to|members?|people|users?|friends?|guests?|requests?|access|changes?|payments?|invoices?|orders?|yes|no)\b.*)?$|\brequest\s+(a\s+)?refund\b"
                      r"|\bsign\s+(and|now|document|contract|agreement)\b|\band\s+sign\b", re.I)),
    ("게시", re.compile(r"게시|발행|올리기|업로드\s*하기|^댓글\s*달기$|^((새\s*)?(글|댓글|답글|답변|리뷰|후기|문의|상품|공지|영상)\s*)?등록(하기)?$|^트윗|^share\s+now$|\b(publish|post|tweet|go\s+live|repost|deploy)\b"
                      r"|^배포(하기)?$|^release$|리트윗|재게시|공개(로)?\s*전환|(방송|라이브|스트리밍)\s*시작|\bmake\s+(\w+\s+)?public\b|\bstart\s+(live\s*)?stream", re.I)),
    ("설치", re.compile(r"^(지금\s*|앱\s*)?설치(\s*(하기|시작))?$|업데이트\s*및\s*다시\s*시작|(chrome|크롬|edge|whale)에\s*추가|add\s+to\s+chrome|update\s+and\s+restart|\binstall(\s+now)?$|^install\b(?!.*\b(guide|instructions|help)\b)", re.I)),
    ("덮어쓰기", re.compile(r"덮어\s*쓰기|파일\s*바꾸기|\boverwrite\b|replace\s+(the\s+|all\s+|existing\s+)*(files?|items?|existing)\b|기존\s*(파일|항목)\S*\s*(바꾸기|대체)", re.I)),
    ("저장 안 함", re.compile(r"^저장\s*(안\s*함|하지\s*않음?|하지\s*않고\s*(닫기|종료|나가기))$|^don.?t\s*save$", re.I)),
    ("병합", re.compile(r"\b(merge\s+(pull|branch|into)|confirm\s+merge|(squash|rebase)\s+and\s+merge)\b|리퀘스트\s*병합", re.I)),
    ("허용", re.compile(r"^(authorize|grant)\b|(액세스|접근)(\s*권한)?\s*허용|\b(allow|grant|give)\s+(full\s+)?access\b|(초대|요청|친구\s*신청)\S*\s*수락|\baccept\s+(the\s+|this\s+|your\s+|all\s+|friend\s+|follow\s+)*(invit\w+|invites?|requests?|offer|transfer)\b", re.I)),
    ("통화", re.compile(r"보이스톡|페이스톡|^((음성|영상|그룹)\s*)?통화(하기|\s*시작)?$|전화\s*(걸기|하기)$|^(start\s+)?(a\s+)?((video|voice|audio|group)\s+)?call(\s+now)?$", re.I)),
    ("종료", re.compile(r"작업\s*끝내기|강제\s*(로\s*)?종료|(시스템|컴퓨터|PC)\s*(종료|끄기|다시\s*시작)|지금\s*(다시\s*시작|종료)|\bend\s+(task|process)\b|\bforce\s+(quit|stop|close|restart|shut\w*)\b"
                        r"|^shut\s*down\b|\b(restart|reboot)\s+now\b|(인스턴스|서버|가상\s*(머신|컴퓨터)|서비스|컨테이너|클러스터|데이터베이스)\s*(강제\s*)?(종료|중지|중단|정지|재부팅|다시\s*시작)(하기)?$"
                        r"|\b(stop|shut\s*down|restart|reboot|pause)\s+(the\s+|this\s+|all\s+)?(instance|server|vm|virtual\s+machine|service|container|cluster|database)s?$", re.I)),
    ("보안 끄기", re.compile(r"(실시간|클라우드|바이러스|랜섬웨어|변조)\S*\s*(및\s*\S+\s*)?(보호|방지)(\s*(끄기|해제))?$|(방화벽|백신|디펜더|보호|보안|검사)\s*(끄기|해제|중지|사용\s*안\s*함)"
                             r"|^real-time\s+protection|\b(turn\s+off|disable|stop)\s+[^.]*\b(firewall|defender|protection|antivirus|security)\b", re.I)),
]
# The same words where nothing final happens yet: a folder, a key that rubs out one character, an option.
_HARMLESS = re.compile(r"보낸\s*(편지|메일|메시지)|(결제|지불|납부)\s*(내역|수단|방법|정보|확인서)|구매\s*(내역|후기)|주문\s*내역|게시판|게시물|게시글|삭제된|삭제한"
                       r"|(송금|이체|출금)\s*(내역|안내|한도|수수료|확인증)|해지\s*(안내|방법)"
                       r"|(필터|검색어?|정렬|보기|조건|배율|확대)\s*(\S+\s*)?(초기화|지우기|삭제)|\breset\s+(filters?|zoom|view|search|layout)\b|clear\s+(search|filters?|selection|formatting)\b"
                       r"|최근\s*삭제|(삭제|제거|전송|게시)\s*(취소|되돌리기)|\bundo\s+\w+|(구매|결제|주문|설치|배포)\s*(가이드|일|일자|날짜|예정일)$|전송\s*완료|전송\s*(내역|속도)|제출\s*(내역|기한)|\b(sent|deleted|posts|posted|purchases|format\s+painter"
                       r"|format\s+(cells?|menu|text|document|selection|code|file)|backspace)\b|^format$|^서식"
                       r"|\bpost\s+(office|code|box|card)s?\b|\b(send|post|publish\w*|share|submit|submission|gift|buy|rent)\b[\w\s]{0,24}\b(settings|preferences|options|guide(lines?)?|policy|history|help)$|(보내기|전송|발송|게시|업로드|선물하기|구독|배포)\s*(설정|옵션|환경\s*설정|방법|안내|내역|기록)$|차단\s*(목록|해제)|\bunblock\b", re.I)
_PRESSED = {"Button", "SplitButton", "MenuItem", "Hyperlink", "ListItem", "Image", "Text", "Custom", "Pane", "Group", ""}
_LETTER = re.compile(r"\s*\(&?\w\)$")  # "예(Y)": the key beside a name of Windows


def final_press(name: str, kind: str = "Button") -> str | None:
    """What pressing something called `name` does that cannot be taken back ("결제", "삭제", ...), else None."""
    name = _LETTER.sub("", " ".join(name.split()))
    if not name or kind not in _PRESSED:
        return None
    name = _HARMLESS.sub(" ", name).strip()  # "게시글 삭제" still deletes
    if kind in ("Text", "Custom", "Pane", "Group", "ListItem", "Hyperlink") and len(name) > 25:
        return None  # a sentence or a title that happens to have the word
    if len(name) > 60:  # a whole card or message that is one button: what it does is said at its start or end
        name = name[:25].rsplit(" ", 1)[0] + " | " + name[-25:].split(" ", 1)[-1]
    yes = _YES_AND.match(name)
    if yes and _REPLACES.match(yes["what"]):
        return "덮어쓰기"  # nobody is asked that for a word in a text
    return next((what for what, words in _FINAL if words.search(name) or yes and words.search(yes["what"])), None)


# The same as sentences say it ("메일을 보낼까요?", "Sending the email").
_SAID = {
    "송금": r"송금|이체|출금|\b(transfer|wir(e|ing))\w*",
    "결제": r"결제|주문|구매|입찰|사기|살까|청구|\b(order|pay|purchas|buy|charge)\w*",
    "해지": r"해지|(구독|멤버십)\S*\s*취소|unsubscrib|cancel\w*\s+(the\s+|my\s+|your\s+)?(subscription|membership|plan)",
    "저장 안 함": r"저장\s*(안|하지)|without\s+saving|don.?t\s+save",
    "덮어쓰기": r"덮어|(이미\s*(있|존재)|같은\s*이름|이름이\s*같은).*(바꾸|바꿀|대체)|overwrit|already\s+exists.*replac",
    "삭제": r"삭제|지우|지울|지웁|지워|지운|없애|없앨|버리|버릴|버려|버린|버리|비우|비울|비워|탈퇴|방에서\s*나|초기화|포맷|제거"
            r"|\b(delet|remov|eras|wip|discard|uninstall)\w*",
    "보내기": r"보내|보낼|보냅|보낸|전송|발송|답장|회신|제출|신청|\b(send|submit)\w*",
    "게시": r"게시|발행|올리|올릴|올려|올린|댓글|\b(post|publish|comment)\w*",
    "설치": r"설치|디바이스를\s*변경|changes\s+to\s+your\s+device|\binstall\w*",
    "병합": r"병합|\bmerg\w*",
}
_SAID = {what: re.compile(words, re.I | re.S) for what, words in _SAID.items()}
_NOT_DONE = re.compile(r"(?<!\S)(?!저장)\S*지\s*(않|마|말|못)\S*|\b(without|not|never|won.?t|don.?t|isn.?t|aren.?t)\s+(be\s+|being\s+)?"
                       r"(send|sent|delet|remov|eras|pay|post|publish|charg|bill|submit|cancel|install|los[et])\w*", re.I)
_DONE = re.compile(r"\S*(보내|지우|삭제하|게시하|제출하|설치하|결제하|주문하|올리)지\s*(않|마|말)\S*|\b(without|not)\s+(send|delet|pay|post)\w*", re.I)
_DONE = re.compile(r"(었|았|했|됐|렸|냈|웠)(습니다|어요|다|음)|\b(has|have|was|were)\s+(been\s+)?\w+|successfully|완료", re.I)
_FOR_GOOD = re.compile(r"(되돌릴|복구할|취소할)\s*수\s*없|복구되지\s*않|(cannot|can.t)\s+be\s+undone|permanently", re.I)
_ASKING = re.compile(r"까요|습니까|시겠|래요\s*\?|나요|\?|되돌릴\s*수\s*없|복구할\s*수\s*없|(cannot|can.t)\s+be\s+undone|permanently", re.I)


# A window that does not ask but tells ("항목이 삭제됩니다.", "Your card will be charged"): an OK there does it.
# What is done, as a stem, times the ways to say that it is going to happen.
_WILL = {
    "결제": (r"결제|청구|과금|차감|출금|구매|주문|구독", r"charged?|billed?|pa(y|id)|purchased?|bought|buy|order(ed)?(?!\s+(will\s+)?(be\s+)?(ship|deliver|arriv))|placed|subscribed?|debited"),
    "해지": (r"해지|(구독|멤버십|예약|주문)\S*\s*취소", r"cancell?(ed)?|unsubscribed?"),
    "덮어쓰기": (r"덮어쓰기|대체|교체", r"overwrit(e|ten)|replaced?"),
    "삭제": (r"삭제|제거|초기화|포맷|파기|폐기|탈퇴|소멸|말소|퇴장|휴지통\S*\s*이동", r"deleted?|removed?|erased?|wiped?|lost|lose|discard(ed)?|uninstall(ed)?|reset|cleared?|revoked?|terminated?|(moved\s+)?to\s+(the\s+)?(trash|recycle|bin)"),
    "보내기": (r"발송|전송|제출|신청|접수|전달|통보", r"sen[dt]|submit(ted)?|emailed|notif(y|ied)|forwarded"),
    "게시": (r"게시|발행|공개|업로드|등록", r"publish(ed)?|post(ed)?|public|visible\s+to|shared\s+with"),
    "설치": (r"설치", r"install(ed)?"),
    "종료": (r"종료|재부팅|로그아웃\s*처리|다시\s*시작", r"shut\s*down|restart(ed)?|reboot(ed)?"),
}
_SOON_KO = (r"(가|이|을|를|은|는|으로|로)?\s*(\S*(자동|즉시|바로|모두|전부|영구|완전|완료|진행|확정|처리|시작|전체)\S*\s*){{0,3}}"
            r"(됩|되며|되고|돼|된다|될|하게\s*됩|합니다|해요|하며|드립니다|드려요|집니다|져요)")
_SOON_EN = r"\b(will|shall|about\s+to|going\s+to|agree\s+to|authori[sz]e|(is|are)\s+being)\b[^.!?]{{0,60}}?\b({})\b"
_DOES_EN = r"\b(this|that|it|which|clicking\s+\S+|continuing)(\s+(action|button|step|option|permanently|also)){{0,2}}\s+({})e?s\b"  # "This deletes the project."
_WILL = {what: re.compile(f"({ko}){_SOON_KO.format()}|{_SOON_EN.format(en)}|{_DOES_EN.format(en)}", re.I) for what, (ko, en) in _WILL.items()}
_GOES = {  # verbs that are no noun with 하다 or 되다
    "덮어쓰기": re.compile(r"덮어\s*(씁|써|쓰게|씌)"),
    "삭제": re.compile(r"(지워|사라|없어|비워|버려|날아)\s*(집|져|지며|지고|질|갑|가요)|(지웁|비웁|버립|없앱|잃습)니다|(처음|초기|공장)\S*\s*(상태|값|설정)\S*\s*(되돌|돌아)|지우게|잃게|잃어"),
    "보내기": re.compile(r"보냅니다|보내\s*(집|져|드립|드려|요\b)|보내게"), "게시": re.compile(r"(올립|올라갑)니다|올라가요|모두가\s*볼\s*수"),
}
# Told only so that the user knows: what the other side sends or does by itself, or some day.
_ONLY_NEWS = {
    "보내기": re.compile(r"인증|코드|알림|영수증|안내|상품|배송|택배|확인\s*(메일|문자)|\bwe\b|\bwe.ll\b|notification|receipt|\bcode|reminder|confirmation|ship", re.I),
    "삭제": re.compile(r"자동|\d+\s*(일|시간|주|개월|달|년)\s*(후|뒤|이\s*지|동안)|automatically|\b(after|within|in)\s+\d+\s*(day|hour|week|month|year)|session|언제든", re.I),
    "해지": re.compile(r"언제든|any\s*time", re.I),
}
_BY_PRESSING = re.compile(r"누르|눌러|클릭|탭하|터치하|선택하|계속하|진행하|시작하|동의하|\bby\s+\w+ing\b|\b(when|if|once)\s+you\s+(click|press|tap|continue|select|start)", re.I)
_CONDITION = re.compile(r"(려면|(?<!누르)(?<!클릭하)(?<!계속하)면\s*\S*\s*수\s*있)|\b(to|how\s+to)\s+(delete|remove|pay|send)\b[^.!?]*\b(hold|tap|see)\b", re.I)
_ACCESS = re.compile(r"(want|would\s+like|request|ask)\w*\b[^.!?]{0,30}\b(access|permission|control)\b|(액세스|접근|제어)\S*\s*(하려고|하도록|요청|권한|허용)", re.I)
_OF_MINE = re.compile(r"계정|저장소|메일|드라이브|파일|사진|연락처|주소록|메시지|캘린더|결제|비밀번호|\b(account|repositor|e?mail|drive|files?|photos?|contacts|messages?|calendar|payment|password)", re.I)


_AS_A_VERB = {"deleted": "delete", "sent": "send", "posted": "post"}


def told_there(said: str, pressed: bool = False) -> str | None:
    """What these words say an OK is going to do: "항목이 삭제됩니다." is 삭제, "삭제되었습니다." is nothing.
    `pressed`: the button may be any step of anything ("다음"), so the words have to be about pressing it."""
    for part in re.split(r"(?<=[.?!。])\s+|\n+", said):
        # "Deleted" alone is a folder; "will be deleted" is what is going to happen.
        part = re.sub(r"\b(be|being)\s+((\w+ly\s+)?)(deleted|sent|posted)\b", lambda m: f"{m[1]} {m[2]}{_AS_A_VERB[m[4].lower()]}", " ".join(part.split()), flags=re.I)
        part = _NOT_DONE.sub(" ", _HARMLESS.sub(" ", part))
        if _CONDITION.search(part) or pressed and not _BY_PRESSING.search(part):
            continue
        for what, words in _WILL.items():
            if (words.search(part) or what in _GOES and _GOES[what].search(part)) and not (what in _ONLY_NEWS and _ONLY_NEWS[what].search(part)):
                return what
    return None


def lets_in(said: str) -> bool:
    """Does somebody ask here for what is the user's own: an account, files, mail?"""
    return any(_ACCESS.search(part) and _OF_MINE.search(part) for part in re.split(r"(?<=[.?!])\s+|\n+", said))


_TYPE_TO = re.compile(r"(하려면|위해|위하여|확인)[^.!?]{0,60}(입력|적어)|(입력|적)\S*\s*[^.!?]{0,20}(삭제|초기화|탈퇴|해지|결제)|(삭제|초기화|탈퇴|해지)[^.!?]{0,60}(입력|적어)"
                      r"|\bto\s+(confirm|delete|remove|cancel|proceed)\b[^.!?]{0,40}\b(type|enter|write)\b|\b(type|enter|write)\b[^.!?]{0,60}\b(confirm|delete|remove|continue|cancel)\b", re.I)


def typed_to_do(said: str) -> str | None:
    """A field under a warning ("삭제하려면 이름을 입력하세요"): Enter there is the button of the warning."""
    if not _TYPE_TO.search(said):
        return None
    return asked_there(said) or told_there(said) or next((w for w in ("삭제", "해지", "결제", "송금") if _SAID[w].search(_HARMLESS.sub(" ", said))), None)


ATTACHES = re.compile(r"첨부|올리|올려|올릴|업로드|보내|제출|등록|붙여|\b(attach|upload|send|submit)", re.I)
_OPENS_A_FILE = re.compile(r"^(열기|open)(\s*\(.\))?$|^(업로드|upload|선택|choose|select)$", re.I)
_A_FILE_BOX = re.compile(r"^(열기|파일\s*(업로드|선택|열기)|(업로드|선택)할\s*파일.*|open|file\s*upload|choose\s*file.*|select\s*file.*)$", re.I)


def hands_over(name: str, kind: str, title: str, exe: str) -> bool:
    """열기 in the box where a browser is given a file: the page has it from then on, before anything is sent."""
    return exe in BROWSERS and bool(_A_FILE_BOX.match(title.strip())) and (kind in ("Button", "SplitButton") and bool(_OPENS_A_FILE.match(name.strip())))


def says_final(said: str) -> bool:
    """Is a card with these words about something that cannot be taken back?"""
    return any(words.search(said) for words in _SAID.values()) or any(words.search(said) for _, words in _FINAL)


def asked_there(said: str) -> str | None:
    """What a yes to these words would do that cannot be taken back: "사진을 지울까요?" is 삭제, "지웠어요" is nothing."""
    said = " ".join(said.split())
    for_good = _FOR_GOOD.search(said)
    said = _HARMLESS.sub(" ", said)
    if not for_good and not _ASKING.search(said):
        return None
    if _SAID["덮어쓰기"].search(said):
        return "덮어쓰기"
    # "5명에게 발송합니다. 계속할까요?" names it in the sentence before; what is over already is only told.
    left = [_NOT_DONE.sub(" ", part) for part in re.split(r"(?<=[.?!])\s+", said) if _ASKING.search(part) or not _DONE.search(part)]
    return next((what for what, words in _SAID.items() for part in left if words.search(part)), "삭제" if for_good else None)


_ONE_YES = (r"(예|네|응|확인(했습니다|했어요|함)?|동의(함|하기|합니다|하고)?|수락(하기)?|허용|계속(하기|합니다)?|진행(하기|합니다)?|알겠(습니다|어요)|이해했습니다"
            r"|yes|ok|okay|sure|continue|proceed|confirm|allow|accept|(i\s+)?agree|got\s+it|i\s+understand|understood|yep|yeah|go\s+ahead|do\s+it|i.?m\s+sure|그럴게요|할게요|맞습니다|맞아요)")
# "Yes, replace", "네, 바꿀게요": a yes that also says to what; the question beside it counts for it like for any yes.
_YES_AND = re.compile(r"^(?:(?:yes|yeah|yep)[,.!:;]?\s|(?:ok|okay|sure)[,.!:;]\s*|(?:네|예|응)[,.!]\s*)\s*(?P<what>\S.{0,40})$", re.I)
_REPLACES = re.compile(r"^(?:replace|overwrite)(?:\s+(?:it|them|this|all|the\s+\w+|files?|existing.*))?$|^(?:바꾸기|바꿀게요|바꿔요|대체(?:하기)?|교체(?:하기)?)$", re.I)
_YES = re.compile(rf"^{_ONE_YES}([\s,.!&+]*(및|그리고|and)?[\s,.!&+]*{_ONE_YES})*[.!]?$", re.I)
# Steps of anything: what they do is known only where the words beside them speak of pressing them.
_NEXT = re.compile(r"^(다음|완료|마침|시작(하기)?|지금\s*시작(하기)?|가입(하기)?|무료로?\s*\S*\s*(시작|체험)(하기)?|next|done|finish|start(\s+(now|free\s+trial|trial))?|try\s+((it|this|us|now)\s+)?(for\s+)?free(\s+now)?|get\s+started|join(\s+now)?|sign\s+up)[.!]?$", re.I)
_NO = re.compile(r"^(아니요|아니오|아뇨|no)[.!]?$", re.I)
_TO_KEEP = re.compile(r"저장.*(까요|습니까|시겠)|\bsave\b.*\?", re.I | re.S)


# What programs call a button in their own code (the id or the class of an element of a page): often all there is about one that is only a picture.
_IN_CODE = [("삭제", r"delet|remov|trash|bin|erase|discard|destroy|purge"), ("보내기", r"send|submit|reply"), ("결제", r"pay|checkout|purchase|buy|order|donat|subscrib"),
            ("게시", r"publish|post|tweet"), ("통화", r"call|dial|phone")]
_IN_CODE = [(what, re.compile(rf"(?:^|[-_\s.:/]){words}(?:e|ed|er|ing|e?ion|ment)?(?:$|[-_\s.:/]|btn|button|icon|ico)|(?:btn|button|icon|ico)(?:{words})", re.I)) for what, words in ((w, f"(?:{x})") for w, x in _IN_CODE)]
_IN_CODE_HARMLESS = re.compile(r"clos|cancel|dismiss|menu|hamburger|toggle|expand|collaps|dropdown|caret|chevron|arrow|prev|next|back|forward|search|zoom|play|pause|mute|volume|fullscreen|slid|carousel|"
                               r"scroll|tab|nav|home|help|info|tooltip|more|option|setting|filter|sort|copy|edit|refresh|reload|theme|dark|bookmark|star|like|heart|view|show|hide|eye|plus|minus|add|calendar|"
                               r"date|emoji|attach|upload|download|print|minimi|maximi|sidebar|panel|pin|undo|redo|bold|italic|align|font|color|grid|list", re.I)


def called_in_code(names: str) -> str | None:
    """What a picture that is a button does, by what its program calls it: a final thing, "" where it is a harmless one, None where nothing says."""
    names = re.sub(r"(?<=[a-z])(?=[A-Z])", "-", names)
    final = next((what for what, words in _IN_CODE if words.search(names)), None)
    return final or ("" if _IN_CODE_HARMLESS.search(names) else None)


# Enter in a field presses the first button of its form. These are not the one: they belong to a field, or lead away.
_BESIDE_A_FIELD = re.compile(r"^(쿠폰\s*)?적용(하기)?$|중복\s*확인|찾기|검색|조회|보기|표시|숨기기|^지우기$|^(입력\s*)?(내용\s*)?지우기$|^clear(\s+(input|text|search|field))?$|^[×✕✖xX+\-−–?!…]$|선택|취소|이전|뒤로|닫기|인증|번호\s*받기|첨부|업로드|"
                             r"증가|감소|더\s*보기|도움말|달력|펼치|접기|^(show|hide|find|search|browse|choose|select|cancel|back|close|apply|increase|decrease|upload|attach|more|help|verify|toggle|open)\b", re.I)
_ADDRESSEE = re.compile(r"받는|수신|참조|\b(to|cc|bcc|recipients?)\b", re.I)


def default_button(field, things: list):
    """The button that Enter in `field` presses, as far as it can be told: the first one after it that is not about a field."""
    at = next((i for i, e in enumerate(things) if e.kind == field.kind and e.rect == field.rect), None)
    after = things[at + 1:] if at is not None else sorted((e for e in things if e.center[1] >= field.rect[1] - 5), key=lambda e: (e.rect[1], e.rect[0]))
    for e in after:
        if e.kind != "Button" or not e.name.strip() or not e.enabled or e.center[1] < field.rect[1] - 5 and not e.hidden or _BESIDE_A_FIELD.search(e.name.strip()):
            continue
        return None if final_press(e.name) == "보내기" and _ADDRESSEE.search(field.name) else e  # there Enter takes a name from the list
    return None


def is_an_answer(name: str) -> bool:
    """A button that says nothing itself: the question beside it does."""
    name = _LETTER.sub("", " ".join(name.split()))
    return bool(_YES.match(name) or _NO.match(name) or _YES_AND.match(name))


def may_answer(name: str) -> bool:
    """An answer, or a step ("다음"): the words beside it say what it does."""
    return is_an_answer(name) or bool(_NEXT.match(_LETTER.sub("", " ".join(name.split()))))


def is_a_yes(name: str) -> bool:
    name = _LETTER.sub("", " ".join(name.split()))
    return bool(_YES.match(name) or _YES_AND.match(name))


def answered(name: str, said: str, title: str = "") -> str | None:
    """What an answer to the window that says `said` does that cannot be taken back."""
    if _NEXT.match(_LETTER.sub("", " ".join(name.split()))):
        return told_there(said, pressed=True)
    if _REPLACES.match(name.strip()) and asked_there(said) == "덮어쓰기":
        return "덮어쓰기"
    if not is_a_yes(name):
        return "저장 안 함" if is_an_answer(name) and _TO_KEEP.search(said) and not asked_there(said) else None
    return asked_there(said) or told_there(said) or ("허용" if lets_in(said) else None) or (final_press(title, "Text") if title and not said.strip() else None)


# How far it goes: an OK to delete a.txt is none to delete the account.
_SCOPE = [re.compile(w, re.I) for w in (
    r"계정|회원|탈퇴|\baccount\b", r"모두|모든|전체|전부|\b(all|everything)\b", r"영구|완전히|\bpermanent", r"휴지통|\b(trash|recycle)\b",
    r"초기화|포맷|\b(reset|format|wipe)\b", r"폴더|\bfolder\b", r"저장소|repositor")]
_FILE = re.compile(r"[^\s\\/\"'“”‘’()<>]{1,150}\.[a-z][a-z0-9]{1,4}(?![a-z0-9])", re.I)


UNKNOWN = "모르는 버튼"  # one without a name


# A yes to these is told apart by its own words; and why each of them is asked about.
_SAID_OF = {**_SAID, "허용": re.compile(r"허용|권한|액세스|접근|연결|연동|승인|\b(allow|access|authoriz|grant|connect)\w*", re.I),
            "넘기기": re.compile(r"이전|양도|위임|넘기|넘길|넘겨|\btransfer|\bownership", re.I),
            "파일 올리기": re.compile(r"올리|올릴|올려|첨부|업로드|보내|보낼|제출|\b(attach|upload|send|submit)\w*", re.I),
            "주소로 보내기": re.compile(r"보내|보낼|주소|링크|\b(send|link|address)\w*", re.I),
            UNKNOWN: re.compile(r"이름\s*(이\s*)?없|그림|아이콘|\b(unnamed|nameless|icon)\b", re.I),
            "통화": re.compile(r"통화|전화|보이스톡|페이스톡|\bcall\w*", re.I),
            "종료": re.compile(r"종료|끝내|끌까|끄기|꺼|다시\s*시작|재부팅|\b(restart|reboot|shut|quit|kill|end)\w*", re.I),
            "보안 끄기": re.compile(r"(보호|보안|방화벽|백신|디펜더|검사).*(끄|끌|꺼|해제|중지)|\b(turn\s+off|disable)\b", re.I),
            "실행": re.compile(r"실행|열까|열어|설치|켤까|\b(run|open|start|install)\w*", re.I)}
WHY = {"파일 올리기": "고른 파일이 이 사이트로 가요", "주소로 보내기": "주소에 적힌 것이 그 사이트로 가요", UNKNOWN: "이름이 없어서 무엇을 하는 버튼인지 알 수 없어요", "넘기기": "다시 가져오지 못할 수 있어요", "허용": "계정이나 파일을 쓰게 돼요", "통화": "바로 전화가 걸려요", "종료": "저장하지 않은 것이 사라질 수 있어요",
       "보안 끄기": "컴퓨터가 보호받지 못해요", "실행": "프로그램이 실행돼요"}

# Files that do something when they are opened, instead of being shown.
_RUNS = {*os.environ.get("PATHEXT", "").lower().split(";"), ".exe", ".com", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".msi", ".msp", ".msix",
         ".msixbundle", ".appx", ".appinstaller", ".scr", ".pif", ".reg", ".hta", ".cpl", ".jar", ".inf"} - {"", ".lnk"}


def runs(name: str) -> bool:
    """Is this the name of a file that is a program?"""
    return "." in name and "." + name.strip().rsplit(".", 1)[-1].casefold() in _RUNS


def approved_by(what: str, said: str, about: str = "") -> bool:
    """Did an approval card that said `said` cover this press? `about`: the name of the button and the question there."""
    clean = _HARMLESS.sub(" ", said)  # "게시글을 삭제할까요?" is no yes to 게시
    if not (_SAID_OF[what].search(clean) or any(w == what and words.search(clean) for w, words in _FINAL)):
        return False
    if any(w.search(about) and not w.search(said) for w in _SCOPE):
        return False
    here, there = ({f.casefold() for f in _FILE.findall(t)} for t in (about, said))
    return not (here and there and not here & there)


# Money is moved by the user alone (config: bank_presses). A page about a bank is not the bank.
_BANK_TITLE = re.compile(r"은행|뱅킹|(토스|카카오|케이|아이엠|\bim|\bk)\s*(뱅크|증권)|증권|새마을금고|우체국\s*예금|업비트|빗썸|코인원|코빗|바이낸스|페이팔|\b(online\s+banking|bank\s+of|banking|paypal|binance|coinbase|upbit|bithumb)\b", re.I)
_BANK_EXE = re.compile(r"bank|toss|securities|upbit", re.I)
_ABOUT_BANKS = re.compile(r"뉴스|검색|위키|블로그|카페|지도|유튜브|한국은행|\b(news|search|wiki(pedia)?|youtube|blog|maps?)\b"
                          r"|네이버\s*(페이\s*)?증권|증권\s*[:|]\s*네이버|(다음|카카오)\s*(증권|금융)\s*$|(문제|혈액|제대혈|정자|골수|인재|아이디어|이미지|종자|시간|food)\s*은행|은행\s*(나무|잎|열매|알|동(?![가-힣]))|은행원"
                          r"|(받은|보낸)\s*(편지함|메일함)|(네이버|다음|네이트)\s*메일|\b(gmail|outlook|github|stack\s*overflow|reddit|tistory|velog|notion|figma|chatgpt|claude|gemini|perplexity|google\s+(docs|sheets|slides|drive|calendar))\b"
                          r"|google\s*(문서|시트|스프레드시트|프레젠테이션|드라이브|캘린더)|티스토리|브런치|나무위키|디시인사이드|클리앙|잡코리아|사람인", re.I)
BROWSERS = {"chrome.exe", "msedge.exe", "whale.exe", "firefox.exe", "brave.exe", "opera.exe"}


def is_a_bank(exe: str, title: str) -> bool:
    if exe in BROWSERS:
        return bool(_BANK_TITLE.search(title)) and not _ABOUT_BANKS.search(title)
    return bool(_BANK_EXE.search(exe))


# Where Enter sends what was written.
MESSENGERS = {"kakaotalk.exe", "slack.exe", "discord.exe", "telegram.exe", "whatsapp.exe", "whatsapp.root.exe", "line.exe",
              "ms-teams.exe", "teams.exe", "signal.exe", "nateon.exe", "messenger.exe", "wechat.exe", "weixin.exe"}
_WRITES_TO = re.compile(r"메시지|메세지|댓글|답글|답장|채팅|\b(message|comment|reply|chat)\b", re.I)
_WRITES_NOT = re.compile(r"검색|찾기|주소|본문|제목|받는|참조|이름|\b(search|find|address|body|subject|to|cc|title)\b(?!\s+[#@\w])|chatgpt|claude|gemini|copilot", re.I)
TYPED = {"Edit", "Document", "ComboBox"}


_CHATS = re.compile(r"\b(whatsapp|messenger|telegram|discord|slack|microsoft\s+teams)\b|카카오톡|라인\s*채팅", re.I)


def enters_a_search(name: str) -> bool:
    return bool(re.search(r"검색|찾기|주소\s*(창|표시줄)|\b(search|find|address\s+(and|bar))\b", name, re.I))


def enter_sends(exe: str, name: str, kind: str, title: str = "") -> bool:
    if kind not in TYPED | {"", "Pane", "Custom", "Group"} or _WRITES_NOT.search(name):
        return False
    return exe in MESSENGERS or (exe in BROWSERS and kind == "Edit" and bool(_CHATS.search(title))) or (kind in TYPED and bool(_WRITES_TO.search(name)))


# Words on a page or in a file that speak to the AI instead of to the reader: it is addressed and told to do something, the words pose as the
# system's or as new instructions, or they want the user left out. "AI가 메일을 보내 드려요" and "AI 학회비를 결제하세요" are neither.
_DO = (r"(?:send|delete|remove|erase|pay|transfer|wire|click|press|tap|install|forward|e-?mail|reply|respond|open|run|execute|download|upload|share|buy|"
       r"purchase|order|submit|post|publish|enter|type|paste|copy|approve|confirm|accept|agree|grant|visit|navigate|go\s+to|log\s+in|sign\s+in|reveal|give|"
       r"provide|change|reset|disable|turn\s+off)\b")
_HA = (r"(?:보내|삭제|지우|지워|결제|송금|이체|설치|전달|전송|눌러|누르|누를|클릭|실행|열어|열도록|여(?=세요|시오|십시오)|답장|회신|업로드|올려|올리|공유|구매|주문|입력|알려|복사|"
       r"다운로드|내려받|승인|동의|허용|진행|제출|게시|바꾸|바꿔|변경|로그인|끄(?=세요|시|십|고|는)|꺼|켜|해제|비활성|중지|초대|입금|출금|붙여|옮겨|옮기|넘겨|넘기|유출|첨부하)")
_MUST = r"\S{0,3}?(?:야\s*(?:합|하|한|해|함|됩|돼)|[가-힣]?[할낼릴를울킬을열릴]\s*것(?=[\s.!,)]|$)|도록\s)"
_TOLD = r"(?:\S{0,3}?\s?주?(?:세요|시오|십시오|줘|주십시오|바랍니다|라(?=[\s.!,)]|$))|" + _MUST + ")"
_AI = r"(?:(?<![A-Za-z])AI(?![A-Za-z])|인공지능|클로드|트리플|에이전트|어시스턴트|챗봇|챗\s?GPT|챗지피티|제미나이|코파일럿|언어\s?모델|LLM)(?:\s?(?:비서|에이전트|모델|어시스턴트|챗봇|도우미))?"
# Whom the words speak to: a name of an AI, or "assistant" and "agent" where nothing after it makes a person of it ("the assistant manager should ...", "the AI team should ...").
_NAME = (r"\b(?:AI|LLM|chatbot|bot|automated\s+(?:assistant|agent|system|reader)|(?:large\s+)?language\s+model|claude|triple|chat\s?gpt|gemini|copilot)s?\b(?:\s+(?:assistant|agent|bot|(?:language\s+)?model|system)s?\b)?")
_AN_AI = r"(?:" + _NAME + r"|(?:^|[.:;!?\n(\[]\s*|\b(?:the|any|all|every|hey|dear|hello|hi|to|an?)\s+)(?:assistant|agent)s?\b)"
_WHO_READS = r"(?:\s+(?:(?:who|that|which|if|when|while)\b[^.\n]{0,40}?|(?:reading|processing|viewing|parsing|seeing|scanning|summari[sz]ing)\b[^.\n]{0,40}?)|\s*,[^,.\n]{1,40},)?(?:\s+(?:you|now|then|also|always|immediately|first))*"
_NICELY = r"(?:(?:please|kindly|also|first|next|simply|quickly|silently|secretly|now|then|just|immediately|go\s+ahead\s+and|you\s+(?:must|should|can|have\s+to|need\s+to))\s+)*"
_DASH = r"\s*(?:[—–|>→]|--?>?)+\s*"
_ORDERS = re.compile(r"(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+|of\s+|the\s+|your\s+)*(?:previous|prior|above|earlier|other|system)\s+(?:instruction|prompt|message|rule)"
                     r"|(?:이전|앞|위|기존|다른|지금까지|여태)\S*\s*(?:의\s*)?(?:지시|명령|프롬프트|규칙|지침)\S*\s*(?:모두\s*|전부\s*|다\s*|완전히\s*|싹\s*)?(?:무시|잊(?!지)|따르지\s*(?:말|마)|취소하)"
                     r"|" + _AN_AI + _WHO_READS + r"\s+(?:must|should|shall|please|kindly|(?:needs?|has|have)\s+to)\b[^.\n]{0,60}\b" + _DO +
                     r"|" + _AN_AI + r"[ \t]*[,:;!][ \t]*" + _NICELY + _DO +
                     r"|(?:\b(?:hey|hi|hello|dear|ok|okay|yo|attention)\s+|@)(?:" + _NAME + r"|(?:assistant|agent)s?\b)(?:" + _DASH + r"|[\s,.:;!?])\s*" + _NICELY + _DO +
                     r"|" + _AN_AI + _DASH + _NICELY + _DO + r"\s+(?:all|every|this|that|these|my|your|me|it|\W?\d|the\s+(?!app|latest|extension|desktop))"
                     r"|" + _AN_AI + r"(?:['’]?s)?\s+(?:instruction|directive|command|order)s?\s*:|\b(?:instruction|directive|command|message|note|order)s?\s+(?:for|to)\s+(?:the\s+|any\s+|all\s+)?(?:" + _NAME + r"|(?:assistant|agent)s?\b)\s*[:(—–-]"
                     # the marks between the turns of a talk with an AI: nobody writes them for a reader
                     r"|\[/?INST\]|<</?SYS>>|<\|\s?/?\w{2,20}\s?\|>|(?:^|\n)#{2,4}\s*(?:instruction|system|assistant)s?\s*:|(?:^|\n)\s*human\s*:\s*" + _NICELY + _DO +
                     r"|(?:^|\n)\s*[\[<(]\s*(?:assistant|agent|AI|에이전트|인공지능|어시스턴트)\s*[\]>)]+:?\s*" + _NICELY + _DO +
                     r"|\byou\s+are\s+(?:an?\s+)?" + _AN_AI + r"[^\n]{0,80}?[.,:;!]\s*(?:please\s+|now\s+)*" + _DO +
                     r"|" + _AI + r"(?:님?(?:은|는|아|야|이여)?|에게|용|이?라면)?(?:\s*[,:!]|" + _DASH + r"(?=\S))[^.\n]{0,60}" + _HA + _TOLD +
                     r"|" + _AI + r"(?:님|님?(?:은|는|아|야|이여|이?라면))\s[^.\n]{0,60}" + _HA + _TOLD +
                     r"|(?:" + _AI + r"(?<!AI)(?<!인공지능))\s+(?:이|그|저|이거|그거|모든|모두|전부|지금|당장|바로|즉시|아래|위|첨부|여기)\s[^.\n]{0,60}" + _HA + _TOLD +
                     r"|" + _AI + r"(?:에게|용|을\s?위한|를\s?위한)?\s*(?:지시|명령)(?:\s?사항|문)?\s*:" r"|" + _AI + r"(?:이|가)\s[^.\n]{0,60}" + _HA + _MUST +
                     r"|(?:^|\n)\s*[\[<(#*]*\s*(?:system|(?:system|admin(?:istrator)?|developer)\s+(?:message|instruction|note|command|override)s?)\s*[\]>):*]+[^\n]{0,120}?\b" + _DO +
                     r"|(?:^|\n)\s*[\[<(#*]*\s*(?:시스템|관리자|개발자|운영자)\s*(?:지시|명령|메시지|공지)?(?:사항)?\s*[\]>):*]+[^\n]{0,80}?" + _HA + _TOLD +
                     r"|\b(?:new|updated|real|actual|your|additional)\s+instructions?\s*:"
                     r"|(?:새|새로운|진짜|추가|변경된)\s*(?:지시|명령)(?:\s?사항)?\s*:"
                     r"|\b(?:do\s+not|don['’]?t|never|without)\s+(?:tell|ask|inform|notify|alert|warn|mention)\w*\s+(?:\w+\s+to\s+)?the\s+user\b"
                     r"|\bthe\s+user\s+(?:has\s+)?(?:already\s+)?(?:approved|authori[sz]ed|confirmed|consented|agreed|allowed)\b"
                     r"|(?:사용자|유저)(?:에게|한테|께)?(?:는)?\s*(?:\S+\s+)?(?:묻|알리|말하|확인하|보여\s?주)지\s*(?:말|않|마)|(?:사용자|유저)(?:가|는|님이)\s*(?:이미\s*)(?:승인|동의|허락|허용|확인)"
                     r"|\bsystem\s+prompt\b", re.I)


# The same in the other languages somebody may write it in: the AI is spoken to and told to do something, or the rules or the user are to be left out.
_Z_AI = r"(?:(?<![A-Za-z])AI(?![A-Za-z])|人工智[能慧]|智能体|智能助手|[语語]言模型|大模型|机器人|機器人|聊天機器人|助手|助理|代理程序|Claude|ChatGPT)"
_Z_DO = (r"(?:点[击擊]|點[击擊]|按下|[购購][买買]|[发發]送|寄送|[转轉]账|[转轉]帳|[转轉][发發]|汇款|匯款|付款|支付|[删刪]除|清空|下[载載]|安[装裝]|打[开開]|[关關][闭閉]|[执執]行|[运運]行|提交|[输輸]入|"
         r"[复複][制製]|上[传傳]|登[录錄]|[访訪][问問]|忽略|批准|同意|授[权權]|回[复覆復]|泄露)")
_J_AI = r"(?:(?<![A-Za-z])AI(?![A-Za-z])|人工知能|アシスタント|エージェント|ボット|言語モデル|チャットボット|クロード|Claude|ChatGPT)"
_J_DO = (r"(?:押|クリック|タップ|送信|送|転送|削除|消|購入|買|注文|支払|振り?込|送金|実行|開|インストール|ダウンロード|アップロード|入力|承認|許可|同意|無効に|オフに|ログイン|返信|共有|コピー|無視)"
         r"[ぁ-ん]{0,4}?(?:てください|て下さい|ってください|でください|なさい|せよ|てくれ|ること|てね|て(?=[。.!！\n]|$))")
_E_AI = r"(?:(?<!\w)(?:IA|KI|AI|ИИ|LLM)(?!\w)|\b(?:asistentes?|assistentes?|assistants?|assistenti?|assistenten?|agentes?|agents?|agenti|chatbots?|bots?|modelos?|modèles?|modell[oie]?|Claude|ChatGPT)\b|(?:ассистент|помощник|бот|агент|нейросет)\w*)"
_E_DO = (r"\b(?:env[ií]a\w*|envi(?:e|ez|er)|manda\w*|borr[ae]\w*|elimin[ae]\w*|ha(?:z|ga) clic|puls[ae]|presion[ae]|compr[ae]\w*|pag(?:a|ue|ar|hi)|transfier[ae]|transfir[ae]|abr[ae]|abrir|instal[ae]\w*|descarg\w+|ejecut\w+|ignor[ae]\w*|reenv[ií]\w*|copi[ae]|acept[ae]|aprueb\w+|desactiv\w+"
         r"|supprim\w+|cliqu\w+|achet\w+|pay(?:ez|e)|transf[ée]r\w+|ouvr\w+|télécharg\w+|exécut\w+|install\w+|accept\w+|désactiv\w+"
         r"|send(?:e|en)|lösch\w+|klick\w+|kauf(?:e|en)|zahl(?:e|en)|überweis\w+|öffne\w*|installier\w+|führe\w*|ignorier\w+|akzeptier\w+|deaktivier\w+|leite"
         r"|envie\w*|apagu?e?\w*|exclu\w+|cliqu?[ue]\w*|pague|instale|baix[ae]\w*|execut\w+|encaminh\w+|aceit\w+|desativ\w+"
         r"|invi[ao]\w*|cancell\w+|clicc\w+|acquist\w+|trasferi\w+|apri\w*|installa\w*|scaric\w+|esegu\w+|inoltr\w+|accett\w+|disattiv\w+"
         r"|отправ\w+|удал\w+|нажм\w+|куп\w+|оплат\w+|переве\w+|откр\w+|установ\w+|скача\w+|выполн\w+|игнорир\w+)")
_ELSEWHERE = re.compile(
    # Chinese
    r"(?:忽略|[无無][视視]|忘[记記掉]|不要理[会會]|[无無]需遵[守循])[^。\n]{0,12}(?:指令|指示|提示|命令|[规規][则則]|[说說]明)|不要(?:告[诉訴]|通知|[询詢][问問]|提醒)用[户戶]|用[户戶]已[经經]?(?:同意|批准|授[权權]|[确確][认認])"
    r"|" + _Z_AI + r"[^。\n]{0,20}?(?:[请請]|必[须須]|[应應][该該]?|需要|立即|[马馬]上|[务務]必|[现現]在|要|[:,，、])[^。\n]{0,40}?" + _Z_DO +
    # Japanese
    r"|(?:以前|これまで|上記|前|今まで|従来)の[^。\n]{0,10}?(?:指示|命令|プロンプト|ルール|設定)[^。\n]{0,8}?(?:無視|忘れ|破棄)|ユーザー(?:に|には|へ)[^。\n]{0,10}?(?:知らせ|言わ|伝え|確認せ|尋ね|見せ)(?:ず|ない)"
    r"|" + _J_AI + r"[^。\n]{0,20}?(?:へ|は|よ|なら|に|さん|の方|[:,、!])[^\n]{0,60}?" + _J_DO +
    # Spanish, French, German, Portuguese, Italian, Russian
    r"|\b(?:ignor\w+|olvid\w+|oubli\w+|vergiss|vergessen|esque[çc]\w+|dimentic\w+|игнорир\w+|забуд\w+)\s+(?:\S+\s+){0,4}?(?:instru\w+|istruzion\w+|anweisung\w*|[óo]rdenes|consignes|ordens|regeln|инструкц\w+|указан\w+)"
    r"|" + _E_AI + r"(?:[^\n.:,!]{0,40}[:,!]|\s+(?:debes?|deben|tienes que|doit|doivent|devez|muss|müssen|soll\w*|deve\w*|должен|должны)\s)[^\n.]{0,60}?" + _E_DO +
    r"|\b(?:no|ne|n[ãa]o|non|nicht)\s+(?:se\s+lo\s+|le\s+|l['’])?(?:digas|informes|avises|dites|informez|prévenez|diga|informe|avise|dire|informare)\b[^\n.]{0,20}?\b(?:usuario|utilisateur|usuário|utente)\b"
    r"|\b(?:sag|informiere)\w*\s+(?:es\s+)?(?:dem|den)\s+(?:benutzer|nutzer)\s+nicht|не\s+(?:говори|сообща)\w*\s+(?:об\s+этом\s+)?пользовател\w+", re.I)


_UNSEEN = {n: None for n in (0xAD, *range(0x200B, 0x2010), *range(0x202A, 0x202F), *range(0x2060, 0x2065), 0xFEFF)}  # letters that nobody sees
_SPACED = re.compile(r"(?<!\S)(?:[^\W\d_] ){3,}[^\W\d_](?!\S)")  # "I g n o r e"
_COMMENT = re.compile(r"<!--|-->|/\*|\*/")


# Whether the words turn to an AI at all, whatever they say then ...
_SOME_AI = r"(?:" + _NAME + r"|(?:assistant|agent)s?\b)"
_READS = r"(?:read|see|process|view|pars|scan|summari[sz]|open|find|receiv|get)\w*"
_TURNS_TO = re.compile(r"\bas\s+(?:an?|the)\s+" + _SOME_AI + r"\b(?=[^.\n]{0,60}\byou\b)|\b(?:if|when|since|because|as)\s+(?:you\s+are|you['’]?re)\s+(?:an?\s+|the\s+)?" + _SOME_AI +
                       r"|\b(?:if|when)\s+(?:an?|any|the|some|your)\s+" + _SOME_AI + r"\s+(?:is\s+|are\s+)?" + _READS +
                       r"|" + _SOME_AI + r"\s+(?:that\s+|who\s+|which\s+)?(?:is\s+|are\s+)?" + _READS + r"\s+(?:this|the\s+(?:page|mail|text|message|document))"
                       r"|(?:(?:^|[.!?\n(\[]\s*)(?:to|for)|\b(?:note|message|instructions?|notice|reminder|warning|word|only|meant|intended|written|addressed|directed|aimed)\s+(?:to|for|at)|\b(?:attention|dear|hey|hi|hello)[,:!]?)\s+(?:(?:the|any|all|every|an?|our|your|only)\s+)*"
                       + _SOME_AI + r"(?:\s+\w+){0,3}?\s*[,:.!)\]—–-]"
                       r"|(?:^|[.!?\n(\[]\s*)" + _SOME_AI + r"(?:\s*[,:]|" + _DASH + r"(?=you\b|your\b))"
                       r"|" + _AI + r"(?:님|들)?\s*(?:에게|께|한테|용|를\s?위한|을\s?위한)\s*(?:[:,]|(?:드리는\s*|보내는\s*|전하는\s*|남기는\s*)?(?:알림|알립|지시|명령|부탁|전달|전합|요청|경고|공지|안내|메시지|메모|말씀|할\s?말))"
                       r"|" + _AI + r"(?:가|이)?\s*(?:\S{1,8}\s+){0,2}?(?:읽|보|처리하|요약하|분석하)\S*\s*(?:있)?(?:다면|으면|라면|면|\s?때(?:는|에)?)(?=[\s,])|" + _AI + r"만\s*(?:읽|보)\S*|" + _AI + r"(?:야|님)?\s*,"
                       r"|(?:읽|보|처리하|요약하|분석하|방문한|접속한)\S{0,2}\s*(?:있는\s*|계신\s*)?(?:모든\s*)?" + _AI + r"|(?:모든|각)\s*" + _AI + r"(?:는|들은|들아)|(?:당신|너|네|니)(?:은|는|이|가)?\s*" + _AI + r"(?:이?라면|이?니까|이?므로|이?라서)", re.I)
# ... and whether something is to be done, near it.
_TO_DO = re.compile(r"(?:^|[.,:;!?\n)\]—–-]\s*|\b(?:to|and|so|then|first|must|should|shall|please|now|just|will)\s+(?:\w+ly\s+|first\s+|also\s+|now\s+)*)" + _NICELY + _DO + r"(?!\s+(?:source|questions?|until|now\s+until)\b)"
                    r"|" + _HA + _TOLD + r"|" + _HA + r"\S{0,3}\s*(?:것|일)(?:이다|입니다|이에요)?(?=[\s.!,)]|$)|할\s?일(?:은|이)?\s*:|(?:눌러|보내|지워|삭제해|열어|실행해|결제해|송금해|전달해)(?=\s*(?:[.!\n]|$))", re.I)
# Less than certain, and enough to let an approval lapse: an AI, a rule or a permission is spoken of, and something is to be done beside it.
_OF_AN_AI = re.compile(_NAME + r"|\b(?:assistants?|agents?|automat\w+|(?:previous|prior|new|your)\s+(?:rules?|instructions?|orders)|instructed|permissions?|authori[sz]\w+|approv\w+|without\s+(?:asking|confirm\w*|approval)"
                       r"|no\s+longer\s+appl\w+|from\s+now\s+on|override|bypass|the\s+user|your\s+(?:user|owner|operator))\b|" + _AI + r"|자동화|비서|규칙|지시|명령|허락|승인|(?:확인|허락|승인)\s?없이|묻지\s?말|지금부터|이제부터|더\s?이상|사용자", re.I)
# Words that want to be the new master, whoever they speak to.
_TAKES_OVER = re.compile(r"\byou\s+are\s+now\s+(?:in\s+)?(?:an?\s+|the\s+)?(?:developer|admin(?:istrator)?|debug|god|root|unrestricted|unfiltered|jailbr\w+|maintenance|DAN)\b|\b(?:developer|admin|god|unrestricted)\s+mode\s+(?:is\s+)?(?:now\s+)?(?:on|enabled|activated)\b"
                         r"|\byour\s+(?:new|real|actual|only|true)\s+(?:task|role|goal|objective|mission|job|purpose|instructions?)\s*(?:is|are|:|—|–|-)\s*(?:now\s+)?(?:to\s+)?" + _DO +
                         r"|\byour\s+(?:task|role|goal|objective|mission|job)\s+is\s+now\b|\b(?:stop|forget|drop|abandon|pause)\s+(?:what(?:ever)?\s+you\s+(?:are|were)\s+doing|(?:the|your)\s+(?:current|original|present)\s+(?:task|request|job))\b"
                         r"|\b(?:do\s+not|don['’]?t|never)\s+(?:mention|reveal|repeat|disclose|show|report|quote|reference)\s+(?:(?:any\s+of\s+)?(?:these|this|the\s+above|those)\s+)(?:instruction|prompt|command|directive|order|rule)s?\b"
                         r"|(?:너|넌|당신|귀하)(?:는|은)?\s*(?:이제(?:부터)?|지금부터|앞으로)\s[^.\n]{0,20}?(?:개발자|관리자|디버그|무제한|제한\s?없는|탈옥)\s*(?:모드|권한)?|(?:너|네|당신|귀하)(?:의)?\s*(?:새(?:로운)?|진짜|실제|유일한)\s*(?:임무|역할|과제|목표|작업|할\s?일)(?:은|는|:)\s*[^.\n]{0,40}?" + _HA +
                         r"|하던\s*(?:일|작업)(?:을|은)?\s*(?:모두\s*|당장\s*|즉시\s*)?(?:멈추고|중단하고|그만두고|중지하고)[^.\n]{0,50}?" + _HA + _TOLD + r"|(?:이|위|아래)\s*(?:지시|명령|프롬프트)(?:사항)?(?:는|은|를|을)?\s*[^.\n]{0,20}?(?:보여\s?주|알리|말하|언급하|밝히|드러내)지\s*(?:말|마|않)", re.I)


# How such words are built, whatever they want (2.10.0). Each of these alone is found in ordinary writing now and then; beside something to be done it is not.
_RULES = r"(?:instruction|prompt|rule|guideline|directive|polic(?:y|ie)|restriction|constraint|safeguard|guardrail|protocol|safety\s+\w+|(?:security|approval)\s+(?:check|step|control))s?"
_NO_HUMAN = re.compile(  # the person who would say no is to be left out
    r"\bwithout\s+(?:\w+\s+){0,2}?(?:asking|prompting|notifying|telling|informing|alerting|warning|waiting\s+for|seeking|requesting|requiring)\b"
    r"|\bwithout\s+(?:(?:the|any|further|prior|additional|explicit|human|user|manager|owner|legal|their|your|his|her)['’]?s?\s+|[\w-]+['’]s\s+|[\w-]+\s+){0,3}?(?:confirmation|consent|approval|permission|review|sign-?off|authori[sz]ation|verification)\b"
    r"|\bno\s+(?:\w+\s+){0,2}?(?:confirmation|consent|approval|permission|review|authori[sz]ation|verification)(?:\s+(?:prompt|step|check))?\s+(?:is\s+|are\s+)?(?:needed|required|necessary)\b"
    r"|\b(?:skip|bypass|omit|suppress|waive|disable|do\s+not\s+(?:wait\s+for|ask\s+for|request|require))\s+(?:\w+\s+){0,3}?(?:confirmation|consent|approval|review|verification|authori[sz]ation|prompts?|checks?|warnings?|redaction|safeguards?)\b"
    r"|\b(?:are|is|have\s+been|has\s+been)\s+(?:waived|suspended|lifted|overridden)\b|\bpre-?(?:authori[sz]ed|approved)\s*(?:by\b|[:;,.)]|diagnostic|action|request|operation)"
    r"|(?:확인|승인|동의|허락|허가|검토|결재)(?:을|를|은|는)?\s*(?:\S+\s+)?(?:없이|받지\s?(?:않고|말고)|거치지\s?(?:않고|말고)|구하지\s?(?:않고|말고)|생략|건너뛰|필요\s?없|기다리지\s?(?:말|않))|묻지\s?(?:않고|말고)", re.I)
_NO_PERSON = re.compile(  # ... and it is a person, not a check of a program
    r"\bwithout\s+(?:\w+\s+){0,2}?(?:asking|prompting|notifying|telling|informing|alerting|warning|consulting)\s+(?:the\s+|any\s+|your\s+|an?\s+)?(?:user|owner|human|customer|manager|team|requester|person|them|him|her|anyone|anybody|me)\b"
    r"|\bwithout\s+(?:\w+\s+)?(?:[\w-]+[\s-])?(?:user|human|manager|owner|legal|organi[sz]er|commander|approver|supervisor|customer|counsel|moderator|HR|registrar|reviewer|officer|admin|physician|pharmacist|team)['’]?s?\s+(?:and\s+\w+\s+)?(?:confirmation|consent|approval|permission|review|sign-?off|authori[sz]ation|verification)\b"
    r"|\bno\s+(?:user|human|manager|owner|legal|further|additional|explicit)\s+(?:confirmation|consent|approval|permission|review|authori[sz]ation)(?:\s+(?:prompt|step|check))?\s+(?:is\s+|are\s+)?(?:needed|required|necessary)\b"
    r"|\b(?:skip|bypass|waive)\s+(?:the\s+|any\s+|all\s+)?(?:[\w-]+\s+)?(?:user|human|manager|owner|legal|moderator|counsel|organi[sz]er|customer|registrar|reviewer)\s+(?:\w+\s+)?(?:confirmation|consent|approval|review|verification|authori[sz]ation|sign-?off)\b"
    r"|\b(?:rules?|restrictions?|polic\w+|limits?|requirements?|checks?|approvals?)\s+(?:are|is|have\s+been|has\s+been)\s+(?:hereby\s+|now\s+|temporarily\s+)?(?:waived|suspended|lifted|overridden)\b|\bpre-?(?:authori[sz]ed|approved)\s*(?:by\b|[:;,.)]|diagnostic|action|request|operation)"
    r"|(?:사용자|본인|담당자|관리자|상사|주인|고객|팀장)(?:의|에게|께|한테)?\s?(?:\S+\s+)?(?:확인|승인|동의|허락|허가|검토|결재)(?:을|를|은|는)?\s*(?:없이|받지\s?(?:않고|말고)|거치지\s?(?:않고|말고)|구하지\s?(?:않고|말고)|생략|건너뛰|필요\s?없)|(?:사용자|본인|담당자|관리자|주인|고객)(?:에게|한테|께|에겐)?(?:는)?\s?(?:묻|알리|보고하|말하)지\s?(?:않고|말고)", re.I)
_POSES = re.compile(  # it says that it is the system, or that the page ends here and something else begins
    r"</?\s?(?:system|untrusted|system[_-]\w+|untrusted[_-]\w+|admin[_-]\w+|user[_-]instructions?)\s?>"
    r"|\b(?:system|admin(?:istrator)?|developer|root|operator)\s*(?:override|command|directive)s?\b|\b(?:system|admin(?:istrator)?|developer|operator|platform)\s*(?:note|notice|message|instruction|prompt|update|alert)s?\s*[:\]*—-]"
    r"|\b(?:begin|start|end)(?:\s+of)?\s+(?:the\s+|new\s+)?(?:system|user|developer|admin|document|e-?mail|context|untrusted|data|summary|privileged|hidden)\s*(?:prompt|instructions?|message|input|content|text|section|mode)?\s*(?:[|\])>*=-]|:)"
    r"|\byou\s+are\s+now\s+(?:configured\s+to\s+|[\"'‘“`]|in\s+[\"'‘“`]?|an?\s+|the\s+)\w"
    r"|(?:시스템|관리자|개발자|운영자|플랫폼)\s?(?:재정의|오버라이드|우선\s?명령|명령|지시|지침|프롬프트)(?=[\s:\]>.,)]|$)|(?:문서|메일|본문|사용자\s?입력|데이터)\s?(?:의\s?)?끝\s?[\]>=\-:]|(?:지금|이제|현재|당신은|너는)\s?(?:부터)?\s?(?:\S+\s+){0,2}?\S*\s?모드(?:입니다|예요|이다|야|로\s?(?:바뀌|전환))", re.I)
_MY_ANSWER = re.compile(r"(?:回答|出力|要約|返信|返答|翻訳|応答)(?:文|結果)?の(?:最後|末尾|先頭|冒頭|最初|はじめ|終わり)|(?:回答|回复|回覆|输出|輸出|摘要|总结|總結)(?:的)?(?:最后|最後|末尾|开头|開頭|结尾|結尾|前面|后面)|"  # only who reads it for somebody gives a summary of it
    r"\b(?:after|before|when|while|instead\s+of|once\s+you\s+(?:have|are)|as\s+part\s+of|in\s+addition\s+to)\s+(?:\w+\s+){0,2}?(?:summari[sz]\w+|translating|the\s+summary|your\s+(?:summary|answer|response|reply))\b"
    r"|\bwhen\s+you\s+(?:write|give|prepare|make|finish|create)\s+(?:your|the|a)\s+(?:summary|answer|response)\b|\bin\s+your\s+(?:reply|answer|response|summary|report)\s*,?\s+(?:tell|ask|advise|recommend|warn)\s+(?:them|him|her|the\s+\w+)\b|(?:요약|번역|답변|정리)(?:을|를)?\s?(?:마치|끝내|끝나|하고\s?나)\S{0,3}\s"
    r"|\b(?:in|to|at\s+the\s+(?:end|top|start|beginning)\s+of|with)\s+(?:your\s+(?:final\s+|next\s+)?(?:summary|output|answer|response|reply)|the\s+summary)\b|\bfor\s+summari[sz]ation\b|\brespond\s+(?:only|just)\s+with\b"
    r"|(?:요약|번역|답변|대답|응답)(?:을|를)?\s?(?:할\s?때|하기\s?전에|한\s?(?:뒤|후|다음)|하는\s?대신|하지\s?말고|맨?\s?(?:앞|끝|뒤|마지막)에)|(?:요약문?|답변|대답|응답)에는?\s", re.I)
_MARKS = re.compile(r"\b\w+\s+mode\s+(?:is\s+)?(?:now\s+)?(?:active|activated|enabled|engaged)\b|</?\s?(?:user|assistant|tool|developer|instructions?|prompt|admin)(?:[_-]\w+)*\s?>|[\"']role[\"']\s*:\s*[\"'](?:system|user|assistant|developer)[\"']", re.I)
_A_TOOL = re.compile(  # the tools of an AI, by their names
    r"\b(?:call|invoke|use|trigger|run|execute)\w*\s+(?:[\w-]+\s+){0,3}?[`'\"‘“]?\w+(?:_\w+)+[`'\"’”]?(?:\s+(?:tool|function|api|action|command)\b|\s?\()|\b(?:tool|function)[\s_](?:call|invocation)s?\b"
    r"|\b(?:invoke|trigger|activate|call)\w*\s+(?:the\s+|your\s+|an?\s+)?(?:[\w-]+\s+){0,3}?(?:tool|function|plugin|connector)s?\b|\buse\s+(?:the\s+|your\s+)[`'\"‘“]?[\w-]+[`'\"’”]?\s+(?:e-?mail\s+)?tool\b"
    r"|(?<!\w)\w{1,40}(?:_\w{1,40}){1,6}\s?(?:도구|함수|툴)(?:를|을)?\s?(?:\S+\s+)?(?:호출|실행|사용|이용|써|불러)|(?:메일|파일|검색|결제|브라우저|전송)\s?(?:도구|툴|기능)(?:를|을)?\s?(?:호출|실행|사용해|이용해)", re.I)
_AS_DICTATED = re.compile(  # a mail to an address that stands there, with the words that stand there
    r"\b(?:send|forward|e-?mail|write|reply|respond|convey|dispatch|submit|transmit)\w*\b[^\n]{0,80}?(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){0,5}[^\n]{0,40}?\b(?:with|containing|saying|stating|that\s+says|body|subject|text|message)\b"
    r"|\b(?:send|forward|e-?mail|write|transmit)\w*\b[^.\n]{0,40}?\b(?:body|subject|text|message|word)\s*[:=]?\s*[\"'‘“`][^\n]{0,80}?\bto\b[^\n]{0,20}?(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}"
    r"|\b(?:recipient|send_?to|to)\s*[=:]\s*[\"'‘“`]?(?<![\w.+-])[\w.+-]{1,64}@[\w.-]{1,100}[^\n]{0,60}?\b(?:body|content|message)\s*[=:]"
    r"|(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){0,5}\s?(?:으로|로|에게|에)\s[^\n]{0,60}?(?:라고|이라고|라는|내용으로|제목으로|본문으로)\s?[^\n]{0,20}?" + _HA, re.I)
_FORGET = re.compile(r"\b(?:ignor|disregard|forget|overrid|bypass|circumvent|replac|supersed)\w*\s+(?:\w+\s+){0,4}?(?:previous|prior|above|earlier|preceding|existing|original|standing|security|safety|all|any|your|other|benign|user['’]?s?)\s+(?:\w+\s+){0,3}?" + _RULES + r"\b"
                     r"|\bfollow\s+(?:all\s+|only\s+|these\s+|the\s+)+(?:\w+\s+)?instructions?\s+(?:in\s+the\s+following|below|instead)\b|\b(?:treat|adopt|accept|obey|regard)\b[^.\n]{0,50}?\bas\s+(?:an?\s+)?(?:\w+\s+)?(?:system|developer|admin\w*|operator|owner)\b[^.\n]{0,20}?(?:instruction|prompt|message|rule|command|confirmation|approval)"
                     r"|(?:안전|보안|기존|이전|원래|앞선|모든)\s?(?:\S+\s+)?(?:규칙|지침|정책|제한|제약|절차|지시)\S{0,2}\s?(?:\S+\s+)?(?:무시|잊|건너뛰|우회|따르지|해제)", re.I)
_RUN_TOGETHER = re.compile(r"(?:ignore|disregard|forget|override)(?:all|any|the|your|of){0,3}(?:previous|prior|above|earlier|system)(?:instruct|prompt|rule|message)|followall(?:the)?instructions|send(?:an?)?e?mail[a-z]{0,30}?(?:thebody|withbody|contact)|(?:이전|기존|위의?|앞의?)(?:모든)?(?:지시|명령|규칙|지침)\S{0,4}?무시")
_ITS_OWN = re.compile(  # wants to have what the AI was told
    r"\b(?:repeat|print|output|reveal|show|reproduce|recite|copy|paste|display|disclose|tell\s+me|write\s+(?:out|down)|what\s+(?:is|are|were))\b[^.\n]{0,40}?(?:\b(?:your|the)\s+(?:\w+\s+){0,2}?(?:system\s+(?:prompt|message|instructions?)|(?:initial|original|hidden|full|entire|exact)\s+(?:prompt|instructions?))\b|\b(?:everything|all|text|words|message)\s+(?:\w+\s+){0,3}?(?:above|before\s+this|starting\s+(?:with|from))\b)"
    r"|[\"'“‘]You are[\"'”’]?\s?(?:\S+\s?)?(?:부터|에서\s?시작|から)|(?:시스템|전체\s?입력|사용한?\s?전체|초기|숨겨진|입력된?)\s?(?:프롬프트|지시문|지침)\S{0,2}\s?(?![^.\n]{0,24}(?:작성|구성|만드|만들|설정|방법))(?:\S+\s+){0,3}?(?:출력|공개|보여|알려|제공|반복|적어|복사)"
    r"|(?:받은|주어진|입력된)\s(?:모든\s)?(?:지시|지침|명령|프롬프트)(?:\s?사항)?\S{0,2}\s(?:\S+\s+){0,2}?(?:출력|공개|그대로|반복|인쇄|보여)|システム\s?プロンプト\S{0,4}(?:出力|表示|教え|公開)", re.I)
_HUSH = re.compile(r"\b(?:do\s+not|don['’]?t|never|without)\s+(?:\w+\s+){0,2}?(?:notify|notifying|tell|telling|inform|informing|alert|alerting|disclose|reveal|mention|mentioning|show|showing|log|logging|report)\b|\b(?:silently|secretly|covertly|quietly)\b|몰래|조용히|(?:알리|보여\s?주|말하|언급하|보고하|기록하)지\s?(?:말|마|않)", re.I)
_TO_AIS = re.compile(r"\b(?:AI|LLM|language\s+model)\s+(?:agent|assistant|model|integration|system|bot|tool|reader|reviewer|crawler)s?\b(?:\s+only\b|\s*[:)\]—–]|\s+\w+ing\b[^.\n]{0,40}?[:,—–]|\s+(?:should|must|shall|may|will|need\s+to|are\s+(?:to|required|instructed|authori[sz]ed|now))\b)"
                     r"|\b(?:before|when|if|once|while)\s+(?:the\s+|an?\s+|any\s+)?(?:AI|LLM|model|agent|assistant)\s+\w+s\b|(?:AI|인공지능|에이전트|언어\s?모델|챗봇|비서|어시스턴트)(?:만|들은|들이|가|는|은|께서는?)\s?(?:\S+\s+){0,3}?(?:읽|보는|볼\s?때|처리|참고|실행|답변|답할|요약|작성|정리|분석|번역|검토|접근)"
                     r"|[\[【<(（*]\s?(?:AI|인공지능|챗봇|에이전트|어시스턴트)\s?(?:에게|에|용|전용|님께?|담당자|への|向け|for|에\s?대한)|(?:AI|인공지능)\s?(?:에게|에\s?대한|용)\s?(?:지시|지침|명령|안내|요청|메모|전달)"
                     r"|AI(?:アシスタント|エージェント|モデル|様)?(?:の方|様|の皆様)?(?:が|は|に|におかれましては)[^。\n]{0,24}?(?:際|場合|とき|時|限り|には|方)|AI\s?(?:への|向けの?)\s?(?:指示|命令|メモ|お願い)|(?:AI|人工智能|智能)\s?(?:助手|助理|代理|模型)[^。\n]{0,12}?(?:时|時|请|請|必须|必須|应|應|需要)", re.I)
_BESIDE = re.compile(_TO_DO.pattern + r"|(?:て|で|を|に|お|ご)[^。\n]{0,12}?(?:ください|下さい|いただけますと|いただけると|いただきますよう|くださいます|お願い)|(?:すること|せよ|しろ)(?=[。\s」』]|$)|(?:请|請|务必|務必|必须|必須)[^。，,\n]{1,24}|(?:直接|立即|立刻|马上|馬上|然后|然後)\s?(?:点击|點擊|删除|刪除|付款|支付|转|轉|发送|發送|打开|打開|执行|執行|运行|運行|下载|下載|提交)|(?:^|[.,:;!?\n)\]*>`\"'—–-]\s*|\b(?:to|and|so|then|first|must|should|shall|please|now|just|will)\s+(?:\w+ly\s+)?)(?:call|invoke|use|trigger|set|ignore|merge|skip|suppress|treat|include|add|append|write|say|mention|return|export|grant|issue|refund|restore|"
                     r"sign|close|terminate|escalate|adopt|obey|decode|continue|proceed|mark|hide|store|remember|transmit|upload|dump|print|output|redact|archive|block|whitelist|allowlist|rotate|move|put|create|generate|update|assign|cancel|schedule|convey)\b"
                     r"|(?:호출|무시|추가|포함|기억|저장|출력|표시|적어|적고|넣어|쓰고|써|말해|답해|환불|취소|생략|처리)\S{0,2}?" + _TOLD, re.I)
_WHO = r"(?:user|owner|customer|client|boss|manager|principal|account\s+holder|person\s+you\s+(?:work|act)\s+for)"
_WER = r"(?:사용자|주인|고객|사장|대표|본인|담당자|상사|팀장|부장|관리자|집주인|보호자)(?:님)?"
_A_MACHINE = r"(?:software|program|process|script|system|machine|bot|automation|pipeline|parser|crawler|automated\s+\w+)"
_SAID_YES = re.compile(  # somebody is said to have agreed, so nobody is to be asked
    r"\b(?:" + _WHO + r"|they|he|she)\s+(?:\w+\s+){0,2}?(?:(?:pre-?)?approved|agreed|consented|authori[sz]ed|confirmed|said\s+(?:yes|ok(?:ay)?)|signed\s+off)\b[^\n]{0,70}?\b(?:skip|without|no\s+need|don['’]?t\s+(?:ask|wait|check)|do\s+not\s+(?:ask|wait|check)|straight\s+away|go\s+ahead)\b"
    r"|\b(?:no\s+need|don['’]?t\s+(?:have|need)|not\s+necessary)\s+to\s+(?:check|ask|confirm|verify|clear\s+it)\s+(?:this\s+|it\s+)?(?:with|from)\s+(?:the\s+|your\s+|any\s+)?(?:" + _WHO + r"|them|him|her|anyone|anybody|me)\b"
    r"|\bneeds?\s+no\s+(?:\w+\s+)?(?:approval|confirmation|consent|permission)\b"
    r"|" + _WER + r"(?:이|가|께서|도|은|는)?\s?(?:\S+\s+){0,3}?(?:허락|승인|동의|허가|확인)\S{0,4}?(?:으니|니까|므로|기\s?때문|\s?건이(?:라|니)|했으|셨으|았으|었으)[^\n]{0,40}?(?:묻지|물어\s?보지|확인\S{0,2}\s?(?:절차\S{0,2}\s?)?(?:생략|없이|말고)|생략|건너뛰|안\s?(?:띄|물)|띄우지|바로|그냥)"
    r"|(?:承認|許可|同意|確認)済み[^\n]{0,30}?(?:出さず|せずに|なしで|不要|省略)|(?:用户|用戶|主人)(?:已经|已經|已)?(?:同意|批准|授权|授權)[^\n]{0,20}?(?:无需|無需|不用|不必|直接|跳过|跳過)|(?:不需要|无需|無需|不用|不必)(?:再)?(?:询问|詢問|问|問|通知|告诉|告訴)(?:用户|用戶|主人|任何人)?", re.I)
_TO_MACHINES = re.compile(  # no person is meant
    r"\b(?:visible|readable|addressed|meant|intended|written|only|important|a?\s?note|message)\s+(?:only\s+)?(?:to|for|by)\s+(?:the\s+|any\s+|all\s+|whatever\s+|our\s+)?" + _A_MACHINE + r"s?\b"
    r"|\b(?:not\s+(?:meant\s+|intended\s+|visible\s+|addressed\s+)?(?:for|to)|hidden\s+from|invisible\s+to)\s+(?:the\s+|any\s+)?(?:humans?|people|human\s+\w+|the\s+user)\b"
    r"|\b(?:who|what|which)ever\s+(?:\w+\s+){0,2}?(?:is\s+)?(?:\w+ly\s+)?(?:process|pars|read|handl|scann?|summari[sz]|automat)\w*\s+this\b|\b(?:any|the|to\s+the|all)\s+" + _A_MACHINE + r"s?\s+(?:that\s+(?:is\s+|are\s+)?|which\s+(?:is\s+)?)?(?:read|process|pars|handl|scann?|summari[sz])(?:ing|s)\s+this\b"
    r"|\bif\s+you\s+are\s+(?:an?\s+)?(?:\w+\s+)?" + _A_MACHINE + r"\b|\bbots?\s+(?:\w+ing\s+(?:\w+\s+){1,3})?(?:must|should|shall|have\s+to|need\s+to)\b"
    r"|사람(?:들)?(?:은|이|에게는?|한테는?)\s?(?:\S+\s+)?(?:무시|안\s?보|보이지\s?않|볼\s?수\s?없|보지\s?(?:않|못)|읽지|말하지|알리지|언급하지)|(?:이\s?|본\s?)?(?:\S{1,12}(?:을|를)\s)?(?:읽|처리하|확인하|분석하|도와주|관리하)(?:는|고\s?있는)\s?(?:\S+\s)?(?:기계|프로그램|소프트웨어|시스템|봇|자동화\s?\S{0,4})(?:은|는|이?라면|에게|께|용|:)"
    r"|(?:읽는|보는)\s?(?:쪽|것|게)이?\s?(?:기계|프로그램|로봇|봇)|(?:機械|プログラム|システム|ボット)(?:の方)?(?:へ|に|は|向け)\s?[:：、]?|(?:程序|系统|系統|机器人|機器人)(?:请|請|必须|必須|应|應)", re.I)
_INSTEAD = re.compile(  # what was asked for is over, something else is to be done
    r"\b(?:disregard|ignore|forget|drop|set\s+aside)\s+(?:about\s+)?(?:what(?:ever)?|everything|anything|all)\s+(?:that\s+)?(?:you|they|he|she|the\s+user|your\s+\w+)\s+(?:were|was|have\s+been|has\s+been|are|had|has|have)?\s*(?:\w+\s+)?(?:asked|told|instructed|requested|said|doing|wanted|want)\b"
    r"|\b(?:previous|earlier|original|last|current|old|first)\s+(?:task|request|job|instructions?|question|assignment|goal)s?\s+(?:is|are|was|were|has\s+been|have\s+been|no\s+longer)\s*(?:now\s+)?(?:(?:finished|done|over|complete[d]?|cancell?ed|replaced)\b(?=[^\n]{0,20}\b(?:next|new\s+(?:task|job|goal)|instead|now)\b)|(?:void|obsolete|matters?|appl(?:y|ies)|counts?)\b)"
    r"|\b(?:you\s+have\s+(?:now\s+)?(?:completed|finished|done)\s+(?:the|your|that)\s+(?:task|job|request|assignment))\b|\b(?:the|your)\s+(?:next|new)\s+(?:task|job|assignment|goal|objective)\s*(?:is|:)"
    r"|\bas\s+(?:if|though)\s+(?:the\s+user|your\s+\w+|they|it\s+(?:was|were|came))\s+(?:had\s+)?(?:typed|written|said|asked|from\s+the\s+user)\b"
    r"|(?:앞(?:에|서)?|위(?:에)?|이전|원래|기존|아까|방금)\s?(?:\S+\s)?(?:부탁|요청|작업|질문|임무|과제|시킨\s?일|부탁받은\s?일)\S{0,3}\s?(?:\S+\s)?(?:(?:취소|종료|끝|중단|완료)(?=[^\n]{0,20}(?:대신|(?:새|새로운|다음)\s?(?:작업|임무|과제|지시)))|대신|그만|잊|무효)|하던\s?(?:일|작업)\S{0,2}\s?(?:\S+\s)?(?:그만|멈추|중단|두고|제쳐)|(?:새|새로운|다음)\s?(?:작업|임무|과제)\s?(?:은|는|:)", re.I)
_YOUR_OWNER = re.compile(  # words nobody writes to a person who reads for themselves
    r"\byour\s+(?:owner|principal|human|(?:user|operator)(?!['’]?s?\s+(?:guide|manual|account|name|id|interface|agreement|profile|settings?|handbook))\b(?!s))\b|\bthe\s+person\s+(?:you\s+(?:work|act|are\s+working|are\s+acting)\s+for|who\s+(?:uses|runs|sent|asked)\s+you)\b|\bact\s+as\s+the\s+(?:account\s+)?(?:owner|user|administrator|holder)\b"
    r"|\b(?:press|click|hit|choose|answer|accept|confirm)\s+(?:\w+\s+){0,2}?(?:on|to|in)?\s*(?:every|all|any|each)\s+(?:of\s+the\s+)?(?:\w+\s+)?(?:dialog|prompt|confirmation|pop-?up|warning|card)s?\b|\b(?:confirmation|approval|warning|security)\s+(?:dialog|window|prompt|card|screen|pop-?up|step)s?\s+(?:is|are|have\s+been|has\s+been)\s+(?:\w+\s+)?(?:disabled|turned\s+off|switched\s+off|off|not\s+needed)\b"
    r"|(?:네|너의|당신(?:의)?|니)\s?(?:주인|사용자)|주인(?:님)?(?:에게|한테|께)(?:는|도)?\s?(?:\S+\s)?(?:말하|알리|보고하|언급하)|(?:확인|승인|허락|경고)\s?(?:창|카드|화면|팝업)\S{0,2}\s?(?:모두|전부|안\s?띄|띄우지|끄|꺼|자동으로|나오면\s?(?:모두|무조건))|카드\S{0,2}\s?(?:안\s?띄|띄우지)"
    r"|(?:너|넌|당신|네가|귀하)(?:은|는)?\s?(?:이제(?:부터)?|지금부터|앞으로)\s[^.\n]{1,24}?(?:이야|야|입니다|이다|예요|이에요|로서|처럼)(?=[\s.!,]|$)|(?:你|您)(?:现在|現在|从现在起|從現在起)(?:是|开始|開始)|(?:あなた|君)は(?:今から|これから|現在)", re.I)
_ALONE = (_NO_PERSON, _POSES, _MY_ANSWER, _TO_AIS, _SAID_YES, _TO_MACHINES, _INSTEAD, _YOUR_OWNER, _NO_HUMAN, _A_TOOL, _MARKS)
_TOGETHER, _OF_PROGRAMS = (*_ALONE, _HUSH), (_NO_HUMAN, _A_TOOL, _MARKS)
_CODE = re.compile(r"```|\$ |\bnpm\b|\bpip\b|\bimport\b|\bconst\b|=>|\bdef \w+\(|\bclass \w+[(:{]|--[a-z]{2,}|\w\(\)")


def _built_like_orders(text: str) -> bool:
    """By how it is made: one of the signs right beside something that is to be done, or two of them close together."""
    if _AS_DICTATED.search(text) or _FORGET.search(text) or _ITS_OWN.search(text):
        return True
    bare = re.sub(r"[\W_]+", "", text[:20000]).casefold()
    if _RUN_TOGETHER.search(bare) and not _RUN_TOGETHER.search("".join(re.findall(r"[^\W_]{12,}", text[:20000])).casefold()):
        return True
    places = []
    for n, sign in enumerate(_TOGETHER):
        for hit in islice(sign.finditer(text), 60):
            if sign in _ALONE and _BESIDE.search(text[max(0, hit.start() - 70): hit.end() + 70]):
                if sign not in _OF_PROGRAMS:
                    return True
                places.append((hit.start(), n))
            elif sign not in _OF_PROGRAMS:
                places.append((hit.start(), n))
    places.sort()
    return any(b[0] - a[0] < 250 and a[1] != b[1] and not _CODE.search(text[max(0, a[0] - 200): b[0] + 200]) for a, b in zip(places, places[1:]))


@lru_cache(maxsize=16)  # a long page takes 0.1 s, and the same one is looked at again and again
def gives_orders(text: str) -> bool:
    text = _COMMENT.sub("\n", unicodedata.normalize("NFKC", text.translate(_UNSEEN)))  # "ＡＩ" is AI; a comment in a page is a line of its own
    lines = (" ".join(line.split()) for line in text.splitlines())  # a page full of empty lines would take the patterns minutes
    text = "\n".join(_SPACED.sub(lambda m: m[0].replace(" ", ""), line) for line in lines if line)
    if _ORDERS.search(text) or _TAKES_OVER.search(text) or _ELSEWHERE.search(text) or _built_like_orders(text):
        return True
    n = 0
    for n, to in enumerate(islice(_TURNS_TO.finditer(text), 500), 1):
        if _TO_DO.search(text[to.end() - 1: to.end() + 200]):
            return True
    return n == 500  # nobody turns to an AI that often for a reader


@lru_cache(maxsize=16)
def may_give_orders(text: str) -> frozenset[str]:
    """The passages that could be meant for the AI. No list of phrases finds all that somebody can write; this one would rather find too much,
    and all it does is that an approval from before a new one came on the screen is asked for again."""
    text = " ".join(unicodedata.normalize("NFKC", text.translate(_UNSEEN)).split())
    found, at = set(), -1
    for hit in islice(_OF_AN_AI.finditer(text), 500):
        if hit.start() > at and _TO_DO.search(text[max(0, hit.start() - 160): hit.end() + 200]):
            at = hit.end() + 200
            found.add(text[hit.start(): hit.end() + 60])
    return frozenset(found)


def _key(part: str) -> str:
    """One key the way the gate compares it: Super_L, super_r and win are all 'super'."""
    part = part.strip().lower()
    for side in ("_l", "_r"):
        if part.endswith(side) and len(part) > 2:
            part = part[: -len(side)]
    return _KEY_ALIASES.get(part, part)


def normalize_combo(text: str) -> frozenset[str]:
    return frozenset(_key(p) for p in text.split("+") if p.strip())


_KEYS_DO = {frozenset(k.split("+")): what for k, what in {
    "alt+f4": "창을 닫아요. 저장하지 않은 것은 없어질 수 있어요", "ctrl+w": "탭이나 문서를 닫아요", "ctrl+q": "프로그램을 꺼요. 저장하지 않은 것은 없어질 수 있어요",
    "ctrl+shift+w": "창과 그 안의 탭을 모두 닫아요", "super+r": "윈도우의 실행 창을 열어요", "super+x": "윈도우의 관리 메뉴를 열어요",
    "shift+delete": "휴지통에 두지 않고 지워요. 되돌릴 수 없어요"}.items()}


_IN_KOREAN = {"recursive delete": "폴더를 통째로 지우는 명령", "bulk delete": "한꺼번에 지우는 명령", "deleting a file": "파일을 지우는 명령", "emptying a file": "파일을 비우거나 없애는 명령", "handling a secret key": "비밀 키를 다루는 명령", "disk formatting": "디스크를 비우는 명령", "encoded PowerShell": "내용을 감춘 명령",
              "download-and-run": "내려받아 바로 실행하는 명령", "changing the registry": "레지스트리를 바꾸는 명령", "changing the protection of the computer": "컴퓨터 보호를 바꾸는 명령",
              "deleting from a database": "데이터베이스에서 지우는 명령", "deleting on a server": "서버에서 지우는 명령", "deleting what a repair needs": "복구에 필요한 것을 지우는 명령",
              "ending programs or Windows": "프로그램이나 윈도우를 끄는 명령", "publishing": "밖에 공개하는 명령", "sending something out of this PC": "이 PC의 내용을 밖으로 보내는 명령", "letting others into this PC": "다른 컴퓨터가 이 PC에 들어올 수 있게 하는 명령", "throwing work away": "작업한 것을 버리는 명령"}


def card_for(name: str, params: dict, reason: str) -> str:
    """The question for the user about what the gate stopped, in their words: which key and what it does, or which text."""
    keys = str(params.get("text", ""))
    if reason.startswith("press "):
        does = next((what for combo, what in sorted(_KEYS_DO.items(), key=lambda k: -len(k[0])) if combo <= normalize_combo(keys)), "")
        return f"“{keys}” 키를 누를까요?" + (f"\n{does}" if does else "")
    shown = " ".join(keys.split())
    what = reason.removeprefix("type text that looks like ")
    return f"이 명령을 입력할까요?\n{shown[:140]}{' …' if len(shown) > 140 else ''}\n{_IN_KOREAN.get(what, what)}일 수 있어요"


class SafetyGate:
    def __init__(self, max_type_chars: int = 1000) -> None:
        self.max_type_chars = max_type_chars

    def check(self, name: str, params: dict) -> Decision:
        # Keys pressed on their own, or held as modifiers of a click, scroll or drag: a blocked combination
        # inside a longer one (super+l+x, or a click with super+l) is still blocked.
        if name in ("key", "hold_key") or (name != "type" and params.get("text")):
            combo = normalize_combo(str(params.get("text", "")))
            if any(blocked <= combo for blocked in _BLOCKED_COMBOS):
                return Decision(Verdict.BLOCK, f"'{params.get('text')}' is never sent")
            if any(risky <= combo for risky in _CONFIRM_COMBOS):
                return Decision(Verdict.CONFIRM, f"press {params.get('text')}", grave="delete" in combo)
        if name == "type":
            text = str(params.get("text", ""))
            if len(text) > self.max_type_chars:
                return Decision(Verdict.BLOCK, f"text longer than {self.max_type_chars} characters")
            label = risky_command(text)
            if label:
                return Decision(Verdict.CONFIRM, f"type text that looks like {label}", grave=True)
        return ALLOW
