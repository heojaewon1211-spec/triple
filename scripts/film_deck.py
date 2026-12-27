"""The bakery's own slide style, as a user would have it: four layouts and no slides. Triple fills it in the film."""
from __future__ import annotations

import copy
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

W, H = 12192000, 6858000
BERRY, PINK, CREAM, BROWN, LEAF, SOFT = "E4334F", "FBDAD6", "FFF8F0", "3B2420", "2F6B4A", "FFE9DC"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def style(path: Path) -> None:
    deck = Presentation()
    deck.slide_width = W
    layouts = list(deck.slide_layouts)
    scratch = deck.slides.add_slide(layouts[6])

    def background(part, colour: str) -> None:
        part.background.fill.solid()
        part.background.fill.fore_color.rgb = RGBColor.from_string(colour)

    def shape(layout, kind, x, y, w, h, colour, first=True) -> None:
        s = scratch.shapes.add_shape(kind, round(x * W), round(y * H), round(w * W), round(h * H))
        s.fill.solid()
        s.fill.fore_color.rgb = RGBColor.from_string(colour)
        s.line.fill.background()
        el = s._element
        for style_ in el.findall(qn("p:style")):
            el.remove(style_)
        moved = copy.deepcopy(el)
        el.getparent().remove(el)
        tree = layout.shapes._spTree
        tree.insert(2 + sum(1 for c in tree if c.get("film")), moved)
        moved.set("film", "1")

    def words(box, x, y, w, h, size, colour, bold, anchor="t", gap=0, level=1) -> None:
        box.left, box.top, box.width, box.height = round(x * W), round(y * H), round(w * W), round(h * H)
        body = box._element.find(qn("p:txBody"))
        bp = body.find(qn("a:bodyPr"))
        for c in list(bp):
            bp.remove(c)
        bp.set("anchor", anchor), bp.set("lIns", "0"), bp.set("wrap", "square")
        old = body.find(qn("a:lstStyle"))
        new = etree.fromstring(f'<a:lstStyle xmlns:a="{A}"><a:lvl1pPr marL="0" indent="0" algn="l"><a:lnSpc><a:spcPct val="105000"/></a:lnSpc><a:spcBef><a:spcPts val="{gap}"/></a:spcBef><a:buNone/>'
                               f'<a:defRPr sz="{size * 100}" b="{int(bold)}"><a:solidFill><a:srgbClr val="{colour}"/></a:solidFill><a:latin typeface="Malgun Gothic"/><a:ea typeface="Malgun Gothic"/></a:defRPr></a:lvl1pPr></a:lstStyle>')
        body.replace(old, new)

    keep = {"표지": layouts[1], "사진과 글": layouts[3], "숫자": layouts[5], "할 일": layouts[2]}
    # every layout starts as a title and one body
    for name, layout in keep.items():
        layout._element.cSld.set("name", name)
        spots = list(layout.placeholders)
        title = next(p for p in spots if p.placeholder_format.type is not None and "TITLE" in str(p.placeholder_format.type))
        body = next((p for p in spots if p.placeholder_format.idx == 1), None)
        if body is None:  # "title only" has none: borrow one
            el = copy.deepcopy(next(p for p in layouts[1].placeholders if p.placeholder_format.idx == 1)._element)
            layout.shapes._spTree.append(el)
            body = next(p for p in layout.placeholders if p.placeholder_format.idx == 1)
        for p in spots:
            if p.placeholder_format.idx not in (title.placeholder_format.idx, 1):
                p._element.getparent().remove(p._element)
        if name == "표지":
            background(layout, BERRY)
            shape(layout, MSO_SHAPE.OVAL, .47, -.16, .74, 1.32, "EF5A70")
            shape(layout, MSO_SHAPE.OVAL, .55, -.02, .58, 1.04, PINK)
            words(title, .07, .30, .46, .2, 66, "FFFFFF", True, "b")
            words(body, .07, .54, .44, .2, 28, "FFE3D6", False)
        elif name == "사진과 글":
            background(layout, CREAM)
            shape(layout, MSO_SHAPE.RECTANGLE, .54, 0, .46, 1, PINK)
            shape(layout, MSO_SHAPE.RECTANGLE, .07, .16, .075, .014, BERRY)
            words(title, .07, .21, .45, .16, 48, BROWN, True, "t")
            words(body, .07, .43, .44, .45, 28, BROWN, False, gap=1100)
        elif name == "숫자":
            background(layout, LEAF)
            shape(layout, MSO_SHAPE.OVAL, .60, .22, .62, 1.10, "3B7F59")
            words(title, .07, .14, .8, .16, 40, "D9F0E1", True, "t")
            words(body, .07, .32, .86, .5, 230, "FFFFFF", True, "ctr")
        else:
            background(layout, PINK)
            shape(layout, MSO_SHAPE.ROUNDED_RECTANGLE, .07, .36, .86, .52, "FFFFFF")
            words(title, .07, .13, .86, .16, 48, BROWN, True, "t")
            words(body, .12, .36, .76, .52, 36, BROWN, False, "ctr", gap=1100)
    ids = deck.slides._sldIdLst
    deck.part.drop_rel(ids[0].rId)
    ids.remove(ids[0])
    master = deck.slide_master._element.find(qn("p:sldLayoutIdLst"))
    wanted = {id(k._element) for k in keep.values()}
    for one in list(master):  # the ones that came with python-pptx go
        if id(deck.slide_master.part.related_part(one.get(qn("r:id"))).slide_layout._element) not in wanted:
            deck.slide_master.part.drop_rel(one.get(qn("r:id")))
            master.remove(one)
    for part in [*keep.values()]:
        for el in part.shapes._spTree:
            el.attrib.pop("film", None)
    deck.save(path)


CHANGES = [
    {"add": "표지", "title": "겨울 신메뉴", "body": ["딸기 케이크가 나와요"]},
    {"slide": 1, "picture": "사진/딸기케이크.png", "x": 53, "y": 6, "w": 46},
    {"add": "사진과 글", "title": "딸기 케이크", "body": ["제철 딸기를 듬뿍", "덜 단 우유 생크림", "하루 스무 개만"]},
    {"slide": 2, "picture": "다운로드/딸기-케이크-겨울에만-구워요.png", "x": 57.5, "y": 14, "w": 39},
    {"add": "숫자", "title": "작년 겨울 케이크 매출은", "body": ["두 배"]},
    {"add": "할 일", "title": "이렇게 팔아요", "body": ["월요일부터 예약 받기", "아침 일곱 시에 굽기", "포스터는 문 앞에 붙이기"]},
]
