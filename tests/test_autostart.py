"""0.2.2: start Triple with Windows (the user's own sign-in entry, no admin)."""
from triple import autostart


class Reg:
    HKEY_CURRENT_USER, KEY_SET_VALUE, KEY_READ, REG_SZ = "HKCU", 2, 1, 1

    def __init__(self):
        self.values = {}

    def OpenKey(self, root, path, reserved=0, access=0):
        assert root == "HKCU" and path == autostart.RUN_KEY
        return self

    def CreateKey(self, root, path):
        return self.OpenKey(root, path)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[name] = value

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], 1

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


def test_on_off_and_status():
    reg = Reg()
    assert not autostart.is_on(reg)
    autostart.set_on(True, reg=reg, python=r"C:\Program Files\Triple\python\python.exe")
    assert autostart.is_on(reg)
    cmd = reg.values["Triple"]
    assert "pythonw.exe" in cmd and "-m triple voice --always" in cmd and "--live" not in cmd
    autostart.set_on(True, reg=reg, python=r"C:\py\python.exe", live=True)
    assert reg.values["Triple"].endswith("--live")
    autostart.set_on(False, reg=reg)
    assert not autostart.is_on(reg)
    autostart.set_on(False, reg=reg)  # already off: no error
