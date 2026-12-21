"""0.2.1: real Windows names control types "EditControl", "ButtonControl" (seen on a real desktop), while
Triple's rules said "Edit", "Button": typing preferred no field, and password-labelled fields were not
masked. Kinds are now normalised where elements are read."""
from triple.uia import Element, WindowsUIA, looks_like_password


class Rect:
    left, top, right, bottom = 0, 0, 100, 30


class Control:
    def __init__(self, name, kind, password=False):
        self.Name, self.ControlTypeName, self.IsPassword = name, kind, password
        self.BoundingRectangle = Rect()


def element(name, kind, password=False) -> Element:
    return WindowsUIA(auto=object())._element(Control(name, kind, password))


def test_kinds_drop_the_control_suffix():
    assert element("검색어", "EditControl").kind == "Edit"
    assert element("보내기", "ButtonControl").kind == "Button"
    assert element("Text", "Text").kind == "Text"


def test_a_field_labelled_password_is_masked_on_real_windows():
    assert looks_like_password(element("비밀번호", "EditControl"))
    assert not looks_like_password(element("비밀번호", "TextControl"))  # the label, not the field


def test_type_into_prefers_the_field_over_its_label():
    from triple.config import Config
    from triple.direct import DirectTools as Direct

    class UIA:
        def elements_in_foreground(self):
            return [element("검색어", "TextControl"), element("검색어", "EditControl")]

    class Plain(Direct):
        uia = None
        cfg = None

    d = Plain.__new__(Plain)
    d.uia, d.cfg = UIA(), Config()
    el, others = d._pick("검색어", d._TYPABLE)
    assert el is not None and el.kind == "Edit" and others == []


def test_an_item_further_down_a_long_list_is_found_there():
    """Windows lists expose only the items shown (seen in File Explorer): when nothing on screen has the
    name, Triple looks inside the lists of the window, as a person would scroll."""
    from triple.config import Config
    from triple.direct import DirectTools as Direct

    asked = []

    class UIA:
        def elements_in_foreground(self, **kw):
            return [element("Android", "ListItemControl")]

        def find_in_lists(self, name):
            asked.append(name)
            return [element("Users", "ListItemControl")] if name == "Users" else []

    class Plain(Direct):
        uia = None
        cfg = None

    d = Plain.__new__(Plain)
    d.uia, d.cfg = UIA(), Config()
    el, others = d._pick("Users", d._PRESSABLE)
    assert el is not None and el.name == "Users" and asked == ["Users"]
    el, others = d._pick("Android", d._PRESSABLE)
    assert el.name == "Android" and asked == ["Users"]  # found on screen: no list search
