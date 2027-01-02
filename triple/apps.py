"""Opening programs at once: "메모장 열어줘" needs no model and no Start menu.

Programs are the ones Windows itself lists in Start (with the names the user sees, Korean ones on a Korean
Windows) plus everyday names people say ("엑셀", "크롬"). The list is kept in %APPDATA%\\triple\\apps.json and
renewed once a day in the background, so finding a program takes well under a millisecond.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from .config import default_config_path
from .sounds import alike

KEPT_S = 3600.0  # the list of programs is made anew after that
# What people say -> what the Start list may call it, then a command that always works on Windows.
ALIASES: dict[str, tuple[tuple[str, ...], str]] = {
    "메모장": (("notepad",), "notepad.exe"), "계산기": (("calculator",), "calc.exe"),
    "그림판": (("paint",), "mspaint.exe"), "탐색기": (("file explorer",), "explorer.exe"),
    "파일탐색기": (("file explorer",), "explorer.exe"), "내컴퓨터": ((), "explorer.exe"),
    "윈도우설정": (("settings",), "ms-settings:"), "설정": (("settings",), "ms-settings:"), "작업관리자": (("task manager",), "taskmgr.exe"),
    "크롬": (("google chrome", "chrome", "구글 크롬"), "chrome.exe"),
    "엣지": (("microsoft edge", "edge", "마이크로소프트 엣지"), "msedge.exe"),
    "웨일": (("naver whale", "whale", "네이버 웨일"), "whale.exe"), "파이어폭스": (("firefox",), "firefox.exe"),
    "엑셀": (("excel", "microsoft excel"), "excel.exe"), "워드": (("word", "microsoft word"), "winword.exe"),
    "파워포인트": (("powerpoint", "microsoft powerpoint"), "powerpnt.exe"), "피피티": (("powerpoint", "ppt"), "powerpnt.exe"),
    "아웃룩": (("outlook", "outlook (classic)"), "outlook.exe"), "한글": (("한글", "한컴오피스 한글", "hwp"), "hwp.exe"),
    "카톡": (("카카오톡", "kakaotalk"), ""), "카카오톡": (("kakaotalk",), ""),
    "디스코드": (("discord",), ""), "슬랙": (("slack",), ""), "노션": (("notion",), ""),
    "줌": (("zoom", "zoom workplace"), ""), "스팀": (("steam",), ""), "스포티파이": (("spotify",), ""),
    "브이에스코드": (("visual studio code", "vs code"), ""), "비주얼스튜디오코드": (("visual studio code",), ""),
    "클로드": (("claude",), ""), "캡처도구": (("snipping tool", "캡쳐도구"), ""), "포토샵": (("adobe photoshop", "photoshop"), ""),
    "피그마": (("figma",), ""), "캔바": (("canva",), ""), "일러스트레이터": (("adobe illustrator", "illustrator"), ""),
    "일러스트": (("adobe illustrator", "illustrator"), ""), "프리미어": (("adobe premiere pro", "premiere pro"), ""),
    "애프터이펙트": (("adobe after effects", "after effects"), ""), "인텔리제이": (("intellij idea", "intellij idea community edition"), ""),
    "파이참": (("pycharm", "pycharm community edition"), ""), "안드로이드스튜디오": (("android studio",), ""), "커서": (("cursor",), ""),
    "팀즈": (("microsoft teams", "teams"), ""), "원노트": (("onenote",), ""), "텔레그램": (("telegram", "telegram desktop"), ""),
    "사진": (("photos",), ""), "카메라": (("camera",), ""), "시계": (("clock", "alarms & clock", "알람 및 시계"), ""), "날씨": (("weather",), ""),
    "스토어": (("microsoft store", "마이크로소프트 스토어", "앱스토어", "store"), "ms-windows-store:"), "스티커메모": (("sticky notes", "포스트잇"), ""),
    "녹음기": (("sound recorder", "voice recorder", "음성 녹음기"), ""), "휴대폰과연결": (("phone link", "your phone", "폰 연결", "사용자 휴대폰"), ""),
    "미디어플레이어": (("media player", "windows media player"), ""), "롤": (("league of legends", "리그 오브 레전드"), ""), "배그": (("pubg: battlegrounds", "pubg", "배틀그라운드"), ""),
    "한컴": (("한컴오피스 한글", "한글", "한컴오피스", "hwp"), "hwp.exe"),
    "제어판": (("control panel",), "control.exe"), "명령프롬프트": (("command prompt", "cmd"), "cmd.exe"),
    "파워셸": (("windows powershell", "powershell", "파워쉘"), "powershell.exe"), "터미널": (("terminal", "windows terminal"), "wt.exe"),
    # Windows' own tools: some are in no Start menu, and an English Windows has none under its Korean name
    "장치관리자": (("device manager", "디바이스 관리자"), "devmgmt.msc"), "디스크관리": (("disk management",), "diskmgmt.msc"),
    "컴퓨터관리": (("computer management",), "compmgmt.msc"), "이벤트뷰어": (("event viewer", "이벤트 표시기"), "eventvwr.msc"),
    "서비스": (("services",), "services.msc"), "작업스케줄러": (("task scheduler",), "taskschd.msc"),
    "레지스트리편집기": (("registry editor", "레지스트리", "regedit"), "regedit.exe"), "디스크정리": (("disk cleanup",), "cleanmgr.exe"),
    "돋보기": (("magnifier",), "magnify.exe"), "화상키보드": (("on-screen keyboard", "화면 키보드", "터치 키보드"), "osk.exe"),
    "문자표": (("character map",), "charmap.exe"), "리소스모니터": (("resource monitor",), "resmon.exe"),
    "성능모니터": (("performance monitor",), "perfmon.exe"), "원격데스크톱": (("remote desktop connection", "원격 데스크톱 연결", "원격 데스크탑"), "mstsc.exe"),
    "볼륨믹서": (("volume mixer", "음량 믹서", "소리 믹서"), "ms-settings:apps-volume"), "글꼴": (("fonts", "폰트"), "ms-settings:fonts"),
}
_KIND = re.compile(r"(?:브라우저|browser|프로그램|어플|앱)$")
_OPEN = re.compile(r"(?:을|를|좀)?(?:열어줘요|열어줘|열어요|열어|켜줘요|켜줘|켜요|켜|실행해줘요|실행해줘|실행해|실행|틀어줘)$")
_LOCK = threading.Lock()


def squash(text: str) -> str:
    return re.sub("[\\s.,!?~。…\u200b-\u200f\u2060\ufeff]+", "", text).casefold()  # Edge calls itself "Microsoft\u200b Edge"


def registered(exe: str) -> str:
    """Where a program is that told Windows its short name ("chrome.exe"), "" when it is not installed."""
    if sys.platform != "win32":
        return ""
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = winreg.QueryValue(root, "Software\\Microsoft\\Windows\\CurrentVersion\\App Paths\\" + exe).strip('" ')
        except OSError:
            continue
        if os.path.isfile(path):
            return path
    return ""


# These are on every Windows; the other commands count only where the program is installed.
_ALWAYS = {"notepad.exe", "calc.exe", "mspaint.exe", "explorer.exe", "taskmgr.exe", "ms-settings:", "ms-windows-store:", "control.exe", "cmd.exe",
           "powershell.exe", "regedit.exe", "cleanmgr.exe", "magnify.exe", "osk.exe", "charmap.exe", "resmon.exe", "perfmon.exe", "mstsc.exe",
           "devmgmt.msc", "diskmgmt.msc", "compmgmt.msc", "eventvwr.msc", "services.msc", "taskschd.msc", "ms-settings:apps-volume", "ms-settings:fonts"}
# Programs that are as good on the web: that page, where the program itself is not on this PC.
SITES = {
    "https://www.figma.com/files": ("피그마", "figma"), "https://www.canva.com": ("캔바", "canva"), "https://www.notion.so": ("노션", "notion"),
    "https://discord.com/app": ("디스코드", "discord"), "https://app.slack.com": ("슬랙", "slack"), "https://open.spotify.com": ("스포티파이", "spotify"),
    "https://miro.com/app": ("미로", "miro"), "https://claude.ai": ("클로드", "claude"), "https://www.instagram.com": ("인스타그램", "인스타", "instagram"),
    "https://www.netflix.com": ("넷플릭스", "netflix"), "https://chatgpt.com": ("챗지피티", "챗gpt", "chatgpt"),
    "https://map.naver.com": ("네이버지도", "네이버맵"), "https://news.naver.com": ("네이버뉴스",), "https://shopping.naver.com": ("네이버쇼핑",),
    "https://mail.naver.com": ("네이버메일",), "https://cafe.naver.com": ("네이버카페",), "https://blog.naver.com": ("네이버블로그",), "https://comic.naver.com": ("네이버웹툰",),
    "https://papago.naver.com": ("파파고", "papago"), "https://map.kakao.com": ("카카오맵",), "https://www.daum.net": ("다음사이트", "daum"), "https://www.tistory.com": ("티스토리", "tistory"),
    "https://www.facebook.com": ("페이스북", "페북", "facebook"), "https://x.com": ("트위터", "엑스사이트", "twitter"), "https://www.threads.net": ("스레드", "threads"),
    "https://www.tiktok.com": ("틱톡", "tiktok"), "https://www.reddit.com": ("레딧", "reddit"), "https://www.linkedin.com": ("링크드인", "linkedin"),
    "https://www.coupang.com": ("쿠팡", "coupang"), "https://www.11st.co.kr": ("11번가",), "https://www.gmarket.co.kr": ("지마켓", "gmarket"), "https://www.auction.co.kr": ("옥션",),
    "https://www.musinsa.com": ("무신사", "musinsa"), "https://www.daangn.com": ("당근", "당근마켓"), "https://www.amazon.com": ("아마존", "amazon"), "https://www.aliexpress.com": ("알리익스프레스", "알리"),
    "https://docs.google.com/document": ("구글문서", "구글독스", "googledocs"), "https://docs.google.com/spreadsheets": ("구글시트", "구글스프레드시트", "googlesheets"),
    "https://docs.google.com/presentation": ("구글슬라이드", "googleslides"), "https://photos.google.com": ("구글포토", "googlephotos"), "https://maps.google.com": ("구글지도", "구글맵", "googlemaps"),
    "https://meet.google.com": ("구글미트", "googlemeet"), "https://gemini.google.com": ("제미나이", "gemini"), "https://www.perplexity.ai": ("퍼플렉시티", "perplexity"),
    "https://ko.wikipedia.org": ("위키백과", "위키피디아", "wikipedia"), "https://namu.wiki": ("나무위키",), "https://stackoverflow.com": ("스택오버플로", "stackoverflow"),
    "https://www.tving.com": ("티빙", "tving"), "https://www.wavve.com": ("웨이브", "wavve"), "https://www.disneyplus.com": ("디즈니플러스", "디즈니", "disneyplus"), "https://www.twitch.tv": ("트위치", "twitch"),
    "https://chzzk.naver.com": ("치지직", "chzzk"), "https://music.youtube.com": ("유튜브뮤직", "youtubemusic"), "https://trello.com": ("트렐로", "trello"), "https://calendar.google.com": ("구글캘린더",),
}


def apps_path() -> Path:
    return default_config_path().with_name("apps.json")


# The pages of Windows' own settings, by what people call them ("블루투스 설정").
_PAGES = {name: page for page, called in {
    "bluetooth": "블루투스 bluetooth", "display": "디스플레이 화면 모니터 해상도 display", "sound": "소리 사운드 볼륨 스피커 마이크 sound", "network-wifi": "와이파이 무선랜 wifi",
    "network-status": "네트워크 인터넷 network", "windowsupdate": "업데이트 update", "powersleep": "전원 절전 power", "batterysaver": "배터리 battery", "personalization": "개인설정 테마 personalization",
    "personalization-background": "배경 배경화면 바탕화면", "notifications": "알림 notifications", "printers": "프린터 printer", "mousetouchpad": "마우스 mouse", "devices-touchpad": "터치패드 touchpad",
    "typing": "키보드 입력 keyboard", "storagesense": "저장소 저장공간 용량 storage", "defaultapps": "기본앱 기본프로그램", "appsfeatures": "설치된앱 앱및기능 앱설치제거 앱제거 프로그램추가제거 프로그램추가/제거 프로그램제거", "startupapps": "시작프로그램 시작앱",
    "dateandtime": "날짜및시간 날짜와시간", "regionlanguage": "언어 language", "privacy-microphone": "마이크권한", "privacy-webcam": "카메라권한", "nightlight": "야간모드 블루라이트",
    "easeofaccess": "접근성", "about": "컴퓨터정보 시스템정보 pc정보", "taskbar": "작업표시줄", "lockscreen": "잠금화면", "multitasking": "멀티태스킹", "clipboard": "클립보드", "network-vpn": "vpn", "signinoptions": "로그인옵션"}.items() for name in called.split()}
_PAGES_ALONE = {"윈도우업데이트", "시작프로그램", "앱설치제거", "프로그램추가제거", "프로그램추가/제거"}
_MAKERS = ("adobe", "microsoft", "jetbrains", "google", "autodesk")
_VERSION = re.compile(r"[\d.]*(\(?(x64|x86|64-?bit|32-?bit|64비트)\)?)?")
_ABOUT = re.compile(r"\bhelp$|도움말$|manuals?\b|설명서|documentation|release notes|website|웹 ?사이트", re.I)  # beside the program
_NO_PROGRAM = re.compile(r"uninstall|제거|read ?me|https?://", re.I)


def _from_the_shell() -> dict[str, str]:
    """What Start shows, asked of Windows' own shell: 0.05 s, where PowerShell takes 2 to 5."""
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()
    try:
        items = comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").Items()
        found = {}
        for i in range(items.Count):
            item = items.Item(i)
            name, app_id = str(item.Name or "").strip(), str(item.Path or "").strip()
            if name and app_id and not _NO_PROGRAM.search(f"{name}\t{app_id}"):
                found[name] = app_id
        return found
    finally:
        items = item = None
        comtypes.CoUninitialize()


def files_called(name: str) -> list[str]:
    """The files of that name in the folder that Explorer shows in front: it may leave the ".exe" out."""
    try:
        import ctypes

        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        try:
            front = ctypes.windll.user32.GetForegroundWindow()
            windows = comtypes.client.CreateObject("Shell.Application", dynamic=True).Windows()
            folders = [str(w.Document.Folder.Self.Path) for w in (windows.Item(i) for i in range(windows.Count)) if w is not None and w.HWND == front]
        finally:
            windows = None
            comtypes.CoUninitialize()
    except Exception:  # noqa: BLE001 - not a folder, or not Windows
        folders = []
    home = os.path.expanduser("~")
    folders = folders or [os.path.join(home, "Desktop"), os.path.join(home, "OneDrive", "Desktop"), os.path.join(home, "OneDrive", "바탕 화면")]
    found = []
    for folder in folders:
        try:
            with os.scandir(folder) as there:
                found += [e.name for e in there if name in (e.name, os.path.splitext(e.name)[0])]
        except OSError:
            pass
    return found


def _start_apps() -> dict[str, str]:
    """{"메모장": "Microsoft.WindowsNotepad_...!App"}: what Start shows, from Windows itself."""
    try:
        found = _from_the_shell()
        if len(found) > 3:
            return found
    except Exception as exc:  # noqa: BLE001 - the slow way then
        print(f"[triple] programs, the quick way: {type(exc).__name__}: {exc}", file=sys.stderr)
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
              "Get-StartApps | ForEach-Object { $_.Name + \"`t\" + $_.AppID }")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                       timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    found = {}
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        name, _, app_id = line.partition("\t")
        if name.strip() and app_id.strip() and not _NO_PROGRAM.search(line):
            found[name.strip()] = app_id.strip()
    return found


def only_opens(text: str, name: str) -> bool:
    """Is `text` nothing but "<name> 열어줘"?"""
    plain = squash(text)
    bare = _OPEN.sub("", plain)
    return bare != plain and bare == squash(name)


def finished_opening(text: str) -> bool:
    """Has the verb been said to its end ("메모장 열어줘")? "크롬 실행" may go on as "실행 중인지 봐줘"."""
    return squash(text).endswith(("줘", "요", "주세요"))


class Apps:
    def __init__(self, path: Path | None = None, scan=_start_apps) -> None:
        self.path = Path(path) if path else apps_path()
        self._scan = scan
        self._names: dict[str, tuple[str, str]] | None = None  # squashed -> (name, app id)
        self._thread: threading.Thread | None = None
        self._looked = -1e9  # when look_again did

    def _use(self, found: dict[str, str]) -> None:
        self._names = {squash(k): (k, v) for k, v in found.items() if squash(k)}

    def load(self) -> None:
        """The kept list now; a new one in the background when it is a day old or missing."""
        data = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        found = data.get("apps") if isinstance(data, dict) else None
        self._use(found if isinstance(found, dict) else {})
        if sys.platform == "win32" and not (found and 0 <= time.time() - float(data.get("at", 0)) < KEPT_S):
            self._thread = threading.Thread(target=self.refresh, name="triple-apps", daemon=True)
            self._thread.start()

    def refresh(self) -> None:
        with _LOCK:
            try:
                found = self._scan()
                if not found:
                    return
                self._use(found)
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
                tmp.write_text(json.dumps({"at": time.time(), "apps": found}, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.path)
            except Exception as exc:  # noqa: BLE001 - the everyday names still work
                print(f"[triple] programs: {type(exc).__name__}: {exc}", file=sys.stderr)

    def find(self, name: str) -> tuple[str, str] | None:
        """(name, target) of the program called `name`, else None: never a guess between several."""
        if self._names is None:
            self.load()
        want = squash(name)
        if not want:
            return None
        names = self._names or {}
        if want in ("인터넷", "브라우저", "웹브라우저", "인터넷브라우저", "internet", "browser", "webbrowser"):
            from .browsers import choose, usual

            path = choose() or registered({"ChromeHTML": "chrome.exe", "FirefoxURL": "firefox.exe", "WhaleHTML": "whale.exe"}.get(usual().split("-")[0], "msedge.exe"))
            return (name.strip(), path) if path else None
        page = _PAGES.get(re.sub(r"(?:설정(?:화면|창)?|settings?)$", "", want.removeprefix("윈도우"))) if want.endswith(("설정", "설정화면", "설정창", "settings")) or want in _PAGES_ALONE else None
        if page and want not in ("설정", "윈도우설정", "settings"):
            return name.strip(), "ms-settings:" + page
        if want in names:
            shown, app_id = names[want]
            return shown, f"shell:AppsFolder\\{app_id}"
        # "크롬", "Chrome", "구글 크롬", "크롬 브라우저": one program, whatever Start calls it
        for said in dict.fromkeys((want, _KIND.sub("", want))):
            if said in names:
                return names[said][0], f"shell:AppsFolder\\{names[said][1]}"
            for key, (others, command) in ALIASES.items():
                if said != key and said not in map(squash, others):
                    continue
                for other in (key, *others):
                    if squash(other) in names:
                        return name.strip(), f"shell:AppsFolder\\{names[squash(other)][1]}"
                for other in (key, *others):
                    same = self._versions(squash(other))
                    if len(same) == 1:
                        return name.strip(), f"shell:AppsFolder\\{same[0][1]}"
                if command and (command in _ALWAYS or registered(command)):
                    return name.strip(), command
        likes = self._like(want)
        if len(want) < 3:
            likes = likes and self._versions(want)  # "한쇼": 한쇼 2022
        likes = likes or self._by_sound(want)
        if len(likes) == 1:
            shown, app_id = likes[0]
            return shown, f"shell:AppsFolder\\{app_id}"
        meant = {key for key, (others, _) in ALIASES.items() if any(alike(want, o) for o in others)} if not likes else set()
        if len(meant) == 1 and (key := meant.pop()) != want:  # "노트패드", where Start calls it 메모장
            hit = self.find(key)
            if hit:
                return name.strip(), hit[1]
        return next(((name.strip(), url) for url, said in SITES.items() if want in said), None)

    def _versions(self, want: str) -> list[tuple[str, str]]:
        """Of that name but for its version ("Windows PowerShell 5.1") and its maker ("Adobe Photoshop 2026")."""
        found = set()
        for shown, app_id in (self._names or {}).values():
            whole = squash(shown)
            at = whole.find(want)
            if at >= 0 and whole[:at] in ("", *_MAKERS) and _VERSION.fullmatch(whole[at + len(want):]):
                found.add((shown, app_id))
        return sorted(found)

    def _like(self, want: str) -> list[tuple[str, str]]:
        """Those whose name begins with it, else those that have it as a whole word ("Acrobat": Adobe Acrobat)."""
        names = self._names or {}
        same = self._versions(want)
        if len(same) == 1:
            return same
        begins = {v for k, v in names.items() if k.startswith(want)}
        if begins:
            return sorted({v for v in begins if not _ABOUT.search(v[0])} or begins)

        def has(shown: str) -> bool:
            words = [squash(w) for w in shown.split()]
            return any("".join(words[i:j]) == want for i in range(len(words)) for j in range(i + 1, len(words) + 1))

        return sorted({v for v in names.values() if has(v[0])})

    def _by_sound(self, want: str) -> list[tuple[str, str]]:
        """"캡컷": CapCut; the whole name first, then how a longer one begins ("깃허브": GitHub Desktop)."""
        whole, begins = set(), set()
        for shown, app_id in (self._names or {}).values():
            words = re.sub(r"\(.*?\)", " ", shown).split()
            words = words[1:] if len(words) > 1 and words[0].casefold() in _MAKERS else words
            while len(words) > 1 and _VERSION.fullmatch(squash(words[-1])):
                words.pop()
            if alike(want, " ".join(words)):
                whole.add((shown, app_id))
            elif not _ABOUT.search(shown) and any(alike(want, " ".join(words[:n])) for n in range(1, len(words))):
                begins.add((shown, app_id))
        return sorted(whole or begins)

    def look_again(self, name: str) -> tuple[str, str] | None:
        """For what was installed since the list was made, and for the first minute, when there is no list yet."""
        if sys.platform != "win32" and self._scan is _start_apps:
            return None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(20)
        elif time.monotonic() - self._looked < 60:
            return None
        else:
            self.refresh()
        self._looked = time.monotonic()
        return self.find(name)

    def near(self, name: str) -> list[str]:
        """What it may have been, to ask or choose from."""
        want = squash(name)
        return [shown for shown, _ in self._like(want)][:8] if len(want) >= 2 else []

    def asked(self, text: str) -> tuple[str, str] | None:
        """The program in "메모장 열어줘": only its name and an opening verb, nothing else."""
        plain = squash(text)
        bare = _OPEN.sub("", plain)
        return (self.find(bare) or self.look_again(bare)) if bare and bare != plain else None


def launch(target: str) -> None:
    """Start it the way Start does (so a program that is a store app works too)."""
    if sys.platform != "win32":
        raise OSError("opening programs is for Windows")
    try:  # Windows' shell itself: a window 0.2 to 0.4 s sooner than through a new explorer.exe
        os.startfile(target)  # noqa: S606 - from the Start list, or a fixed command from ALIASES
    except OSError:
        if not target.startswith("shell:"):
            raise
        subprocess.Popen(["explorer.exe", target])


# windows ----------------------------------------------------------------------------------------------
def visible_windows() -> dict[int, str]:
    """{handle: title} of the ordinary windows on screen."""
    if sys.platform != "win32":
        return {}
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: dict[int, str] = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        tool = user32.GetWindowLongW(hwnd, -20) & 0x80  # WS_EX_TOOLWINDOW: Triple's overlay and the like
        if n and user32.IsWindowVisible(hwnd) and not tool:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            found[int(hwnd)] = buf.value
        return True

    user32.EnumWindows(each, 0)
    return found


def window_called(name: str) -> int:
    return next(iter(windows_called(name)), 0)


def windows_called(name: str) -> list[int]:
    """The window of the program people call `name` (the one used last first). The program is
    the last part of a title ("매출.xlsx - Excel"): a page about it is not it."""
    want = _KIND.sub("", squash(name)) or squash(name)
    names, exes = {want}, set()
    for key, (others, command) in ALIASES.items():
        if want == key or want in map(squash, others):
            names |= {key, *map(squash, others)}
            exes |= {command} if command.endswith(".exe") and command != "explorer.exe" else set()
    windows = visible_windows()
    programs = {h: re.split(r"\s+[-–—|]\s+", title.strip())[-1] for h, title in windows.items()}
    called = [h for h, own in programs.items() if squash(own) in names or alike(want, own)]  # the front one first
    # A browser may have its profile or nothing of its own at the end of the title.
    called += [h for h in windows if exes and h not in called and _exe(h) in exes]
    if not called:  # "명령 프롬프트 닫아줘", where its window is one of the terminal: the one Triple brought up under that name
        hwnd, owner = _BROUGHT.get(want, (0, 0))
        return [hwnd] if hwnd in windows and _process(hwnd) == owner else []
    if len(called) > 1:  # Settings keeps a second window that is never shown; one on another desktop comes after those here
        called = [h for h in called if not _cloaked(h)] or called
    return called


_BROUGHT: dict[str, tuple[int, int]] = {}  # what was opened here: (its window, the process that owns it)


def _exes(name: str) -> set[str]:
    """The files of the program people call `name`, as far as they are known here."""
    want = _KIND.sub("", squash(name)) or squash(name)
    return {command for key, (others, command) in ALIASES.items() if command.endswith(".exe") and command != "explorer.exe" and (want == key or want in map(squash, others))}


def _exe(hwnd: int) -> str:
    return program_of(hwnd).replace("\\", "/").rsplit("/", 1)[-1].lower()


def _process(hwnd: int) -> int:
    if sys.platform != "win32":
        return 0
    import ctypes
    from ctypes import wintypes as w

    pid = w.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(w.HWND(hwnd), ctypes.byref(pid))
    return pid.value


def _cloaked(hwnd: int) -> bool:
    """There for Windows, shown to nobody: a Store app that sleeps, a window on another desktop."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes as w

    hidden = w.DWORD()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(w.HWND(hwnd), 14, ctypes.byref(hidden), 4)
    return bool(hidden.value)


def program_of(hwnd: int) -> str:
    """The path of the program a window belongs to, "" when it cannot be told."""
    if sys.platform != "win32" or not hwnd:
        return ""
    import ctypes
    from ctypes import wintypes as w

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype, kernel32.OpenProcess.argtypes = w.HANDLE, [w.DWORD, w.BOOL, w.DWORD]
    kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    kernel32.CloseHandle.argtypes = [w.HANDLE]
    pid = w.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(w.HWND(hwnd), ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)
    if not process:
        return ""
    try:
        path, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
        return path.value if kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(process)


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    import ctypes
    from ctypes import wintypes

    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def window_center(hwnd: int) -> tuple[int, int]:
    import ctypes
    from ctypes import wintypes

    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left + r.right) // 2, (r.top + r.bottom) // 2


def front_window() -> int:
    if sys.platform != "win32":
        return 0
    import ctypes

    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def _minimized(hwnd: int) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.user32.IsIconic(ctypes.c_void_p(hwnd)))


def is_own(hwnd: int) -> bool:
    """A window of Triple itself."""
    if sys.platform != "win32" or not hwnd:
        return False
    import ctypes

    pid = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value == os.getpid()


def above_us(hwnd: int) -> bool:
    """Is this the window of a program that runs as administrator, while Triple does not? Windows drops every key and
    click for it without a word. Tens of microseconds."""
    if sys.platform != "win32" or not hwnd:
        return False
    import ctypes
    from ctypes import wintypes as w

    kernel32, advapi32 = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = kernel32.OpenProcess.restype = w.HANDLE
    kernel32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel32.CloseHandle.argtypes = [w.HANDLE]
    advapi32.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]

    advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, w.DWORD]
    advapi32.GetSidSubAuthority.restype = ctypes.POINTER(w.DWORD)

    def level(process) -> int | None:
        """What Windows goes by (the integrity level): 0x2000 an ordinary program, 0x3000 one of an administrator."""
        token, size = w.HANDLE(), w.DWORD()
        if not advapi32.OpenProcessToken(process, 0x0008, ctypes.byref(token)):
            return 0x3000 if ctypes.get_last_error() == 5 else None  # not even to be asked
        try:
            label = (ctypes.c_void_p * 16)()  # TOKEN_MANDATORY_LABEL: first of all the address of the level's SID
            if not advapi32.GetTokenInformation(token, 25, label, ctypes.sizeof(label), ctypes.byref(size)):
                return None
            return advapi32.GetSidSubAuthority(label[0], advapi32.GetSidSubAuthorityCount(label[0])[0] - 1)[0]
        finally:
            kernel32.CloseHandle(token)

    ours = level(kernel32.GetCurrentProcess())
    if ours is None or ours >= 0x3000:
        return False
    pid = w.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(w.HWND(hwnd), ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)
    if not process:
        return False
    try:
        return (level(process) or 0) >= 0x3000
    finally:
        kernel32.CloseHandle(process)


def bring_forward(hwnd: int) -> bool:
    """Put a window in front. Windows keeps new windows of other programs back unless asked by the thread
    that has the focus, so join that thread for a moment."""
    import ctypes

    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    if front_window() == hwnd:
        return True
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    mine, theirs = kernel32.GetCurrentThreadId(), user32.GetWindowThreadProcessId(front_window(), None)
    joined = bool(theirs and theirs != mine and user32.AttachThreadInput(mine, theirs, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if joined:
            user32.AttachThreadInput(mine, theirs, False)
    if front_window() != hwnd:
        user32.SwitchToThisWindow(hwnd, True)
    time.sleep(0.02)
    return front_window() == hwnd


def screen_locked() -> bool:
    """Is the screen locked (or does Windows ask for a password over everything)? Clicks and keys reach nothing then."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    try:
        info, size = ctypes.c_void_p(), wintypes.DWORD()
        wts = ctypes.WinDLL("wtsapi32")
        wts.WTSQuerySessionInformationW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
                                                    ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD)]
        wts.WTSFreeMemory.argtypes = [ctypes.c_void_p]
        # WTSSessionInfoEx of this session: a level, then (at 8) its number, its state and its flags; flags 0: locked
        if wts.WTSQuerySessionInformationW(None, 0xFFFFFFFF, 25, ctypes.byref(info), ctypes.byref(size)):
            try:
                if size.value >= 20 and ctypes.c_int32.from_address(info.value + 16).value == 0:
                    return True
            finally:
                wts.WTSFreeMemory(info)
        user32 = ctypes.WinDLL("user32")
        user32.OpenInputDesktop.restype = wintypes.HANDLE
        user32.CloseDesktop.argtypes = [wintypes.HANDLE]
        desktop = user32.OpenInputDesktop(0, False, 0x0100)
        if desktop:
            user32.CloseDesktop(desktop)
        return not desktop
    except (OSError, AttributeError, ValueError):
        return False


def placement(hwnd: int) -> bytes:
    """Where a window is and whether it is small or over the whole screen, to put it back so."""
    if sys.platform != "win32":
        raise OSError("this is for Windows")
    import ctypes

    where = (ctypes.c_uint32 * 11)(44)  # WINDOWPLACEMENT
    if not ctypes.windll.user32.GetWindowPlacement(ctypes.c_void_p(hwnd), where):
        raise OSError("the window does not tell where it is")
    return bytes(where)


def put_back(places: dict[int, bytes]) -> str:
    """Each window as `placement` told, the last one in front."""
    import ctypes

    gone = 0
    for hwnd, was in places.items():
        window, where = ctypes.c_void_p(hwnd), (ctypes.c_uint32 * 11).from_buffer_copy(was)
        if not ctypes.windll.user32.IsWindow(window):
            gone += 1
        elif not ctypes.windll.user32.SetWindowPlacement(window, where):
            return "Error: Windows did not let the window be moved"
    if gone == len(places):
        return "Error: the window is closed by now"
    last = list(places)[-1]
    if ctypes.windll.user32.IsWindow(ctypes.c_void_p(last)) and not _minimized(last):
        bring_forward(last)
    return "OK, as before" + (f" ({gone} window(s) are closed by now)" if gone else "")


def show_as(hwnd: int, way: str) -> None:
    """"min", "max" or "back" (as it was before)."""
    import ctypes

    ctypes.windll.user32.ShowWindowAsync(ctypes.c_void_p(hwnd), {"min": 6, "max": 3}.get(way, 9))
    if way == "min":
        return
    end = time.monotonic() + 1.0
    while _minimized(hwnd) and time.monotonic() < end:  # it is only asked to; brought forward too early it would be put back to its old size
        time.sleep(0.01)
    bring_forward(hwnd)


def close_window(hwnd: int) -> bool:
    """Ask a window to close, as its × does (it may still ask the user something)."""
    import ctypes

    return bool(ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0))  # WM_CLOSE


def _another(hwnd: int, name: str) -> bool:
    """Is this new window plainly of another program than the one called `name` (Chrome's, that came up late, for "엣지")?"""
    want = _KIND.sub("", squash(name)) or squash(name)
    own = {command for key, (others, command) in ALIASES.items() if want == key or want in map(squash, others)}
    if not any(command.endswith(".exe") for command in own):
        return False
    shells = {"explorer.exe", "cmd.exe", "powershell.exe"}  # windows of other programs (the control panel) are theirs
    return _exe(hwnd) in {command for _, command in ALIASES.values() if command.endswith(".exe")} - own - shells


def _begun(name: str) -> list[float]:
    """When each process of the program called `name` that is there now began."""
    if sys.platform != "win32" or not name:
        return []
    import ctypes
    from ctypes import wintypes as w

    class Entry(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t), ("module", w.DWORD),
                    ("threads", w.DWORD), ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD), ("exe", w.WCHAR * 260)]

    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateToolhelp32Snapshot.restype = kernel.OpenProcess.restype = w.HANDLE
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
    kernel.OpenProcess.argtypes, kernel.CloseHandle.argtypes = [w.DWORD, w.BOOL, w.DWORD], [w.HANDLE]
    kernel.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
    exes, want = _exes(name), _KIND.sub("", squash(name)) or squash(name)
    snap = kernel.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == w.HANDLE(-1).value:
        return []
    pids, entry = [], Entry(size=ctypes.sizeof(Entry))
    try:
        more = kernel.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            exe = entry.exe.lower()
            if exe in exes or not exes and alike(want, exe.removesuffix(".exe")):
                pids.append(entry.pid)
            more = kernel.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snap)
    times = []
    for pid in pids:
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            continue
        try:
            began, *rest = (w.FILETIME() for _ in range(4))
            if kernel.GetProcessTimes(handle, ctypes.byref(began), *map(ctypes.byref, rest)):
                times.append(((began.dwHighDateTime << 32) + began.dwLowDateTime) / 1e7 - 11644473600)
        finally:
            kernel.CloseHandle(handle)
    return times


# How many times `timeout` a program may take whose process is there already: Chrome took 24 s for its first window on
# a PC that was busy, and "started" after ten was no answer to "크롬 열어줘".
_WHILE_STARTING = 3


def open_and_wait(target: str, timeout: float = 6.0, should_stop=lambda: False, start=launch, name: str = "") -> str:
    """Start a program and wait only until its window is there and in front. Returns its title, or "".

    Chrome that is still closing takes the order for a new window and closes all the same: then it is started once more."""
    before, first = visible_windows(), front_window()
    below = next((h for h, title in before.items() if h != first and title != "Program Manager" and not _minimized(h)), 0)
    known = "설정" if target.startswith("ms-settings:") else name  # each of its pages comes in the one window of the settings
    closing, asked = bool(_begun(name)), time.time()
    start(target)
    begun, tries = time.monotonic(), 0
    look = begun + 1.0
    deadline, last = begun + timeout, begun + timeout * _WHILE_STARTING

    def brought(hwnd: int, title: str) -> str:
        if name:
            _BROUGHT[_KIND.sub("", squash(name)) or squash(name)] = (hwnd, _process(hwnd))
        return title

    while not should_stop():
        clock = time.monotonic()
        if closing and look <= clock < last:
            look = clock + 0.5
            if not _begun(name):  # all of it is gone, and nothing came
                closing = False
                start(target)
                deadline, last = clock + timeout, clock + timeout * _WHILE_STARTING
        if clock >= deadline:
            if clock >= last or not closing and not any(t >= asked - 0.05 for t in _begun(name)):
                break
            deadline = min(last, clock + 1.0)
        now = visible_windows()
        new = [h for h in now if h not in before and not (name and _another(h, name))]
        if new:
            front = front_window()
            hwnd = front if front in new else new[0]
            if bring_forward(hwnd) or front_window() == hwnd:
                return brought(hwnd, visible_windows().get(hwnd, now[hwnd]))
            tries += 1
            if tries >= 30:
                return ""  # there, but behind another window: nothing may be typed as if it were in front
            time.sleep(0.1)  # a program that is just starting puts up a window for a moment before its own one: looked at anew each time
            continue
        front = front_window()
        if name and front != first and front not in now and time.monotonic() - begun > 0.7 and _exe(front) in _exes(name):
            return brought(front, name)  # its window has no title: a welcome, a question before it begins
        if front != first and front in now and (
                front in before and first in now and not _minimized(first) or front in before and front != below
                or known and front in windows_called(known)):
            return brought(front, now[front])  # it was running: its window came forward, not only what lay below one that has just closed
        if known and front == first and time.monotonic() - begun > 1.0 and front in windows_called(known):
            return brought(front, now.get(front, ""))  # there is one of it, and it was in front already
        time.sleep(0.03)
    return ""
