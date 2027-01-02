"""2.10.0: picture files made smaller, turned, saved as another kind and without what is hidden in them (triple/pictures.py)."""
import io
import subprocess
import types

import pytest
from phone_photos import DEADLY, PHONE, SEEN_THROUGH, TWO
from PIL import Image, ImageOps
from test_fast_paths import E, desk  # noqa: F401 - a fixture
from test_v290_new import home  # noqa: F401 - a fixture

from triple import files, pictures
from triple.reflex import Reflex


def photo(path, size=(400, 300), orientation=1, place=True, **more):
    """A photo as a phone makes it: red at the top as the camera lay, and with the place in it."""
    img = Image.new("RGB", size, "blue")
    img.paste("red", (0, 0, size[0], size[1] // 4))
    exif = img.getexif()
    exif[0x0112], exif[0x010F], exif[0x0132] = orientation, "PhoneMaker", "2026:12:24 10:00:00"
    if place:
        exif.get_ifd(0x8825).update({1: "N", 2: (37.0, 33.0, 59.0), 3: "E", 4: (126.0, 58.0, 40.0)})
    img.save(path, exif=exif, **more)
    return path


def near(pixel, colour):
    return all(abs(a - b) < 40 for a, b in zip(pixel[:3], colour))


RED, BLUE = (255, 0, 0), (0, 0, 255)


def test_sizes_kinds_and_what_is_no_size():
    assert pictures.size_of("50%") == ("percent", 50) and pictures.size_of("절반") == ("percent", 50) and pictures.size_of("") == ("", 0)
    assert pictures.size_of("1,920") == ("long", 1920) and pictures.size_of("가로 800") == ("wide", 800) and pictures.size_of("세로600픽셀") == ("high", 600)
    assert pictures.size_of("2MB") == ("bytes", 2_000_000) and pictures.size_of("500kb") == ("bytes", 500_000) and pictures.size_of("small") == ("long", 1920)
    for odd in ("150%", "0%", "3", "0mb", "커다랗게"):
        with pytest.raises(ValueError):
            pictures.size_of(odd)
    assert pictures.kind_of("JPEG") == "jpg" and pictures.kind_of(".tif") == "tiff" and pictures.kind_of("") == ""
    with pytest.raises(ValueError, match="HEIC"):
        pictures.kind_of("heic")


def test_smaller_and_the_first_one_stays(tmp_path):
    path = photo(tmp_path / "여행.jpg")
    was = path.read_bytes()
    new, told = pictures.change(path, "50%")
    assert new.name == "여행 (작게).jpg" and Image.open(new).size == (200, 150) and path.read_bytes() == was and "200x150" in told and "was 400x300" in told
    assert pictures.change(path, "50%")[0].name == "여행 (작게) (2).jpg"  # never over another
    assert Image.open(pictures.change(path, "가로100")[0]).size == (100, 75) and Image.open(pictures.change(path, "세로30")[0]).size == (40, 30)
    assert Image.open(pictures.change(path, "5000")[0]).size == (400, 300)  # never larger
    assert pictures.where_taken(new)  # nobody asked for that to go
    assert not list(tmp_path.glob("~*"))


@pytest.mark.parametrize("orientation", range(1, 9))
def test_it_stands_upright_however_the_camera_was_held(tmp_path, orientation):
    path = photo(tmp_path / "a.jpg", orientation=orientation, quality=95)
    with Image.open(path) as img:
        from PIL import ImageOps
        right = ImageOps.exif_transpose(img).convert("RGB")
    new, told = pictures.change(path, to="png")
    with Image.open(new) as out:
        assert out.size == right.size and out.getexif().get(0x0112, 1) == 1 and f"was {right.size[0]}x{right.size[1]}" in told
        for spot in ((5, 5), (right.width - 5, right.height - 5), (5, right.height - 5)):
            assert near(out.convert("RGB").getpixel(spot), right.getpixel(spot))


def test_turned_to_the_right(tmp_path):
    path = photo(tmp_path / "a.jpg", quality=95)
    with Image.open(pictures.change(path, turn=90)[0]) as img:
        assert img.size == (300, 400) and near(img.getpixel((295, 200)), RED) and near(img.getpixel((5, 200)), BLUE)
    with Image.open(pictures.change(path, turn=270)[0]) as img:
        assert near(img.getpixel((5, 200)), RED)
    with pytest.raises(ValueError, match="90"):
        pictures.change(path, turn=45)


@pytest.mark.parametrize("name,more", [("a.jpg", {"comment": b"HiddenWords"}), ("a.png", {}), ("a.webp", {}), ("a.tiff", {})])
def test_nothing_hidden_is_left(tmp_path, name, more):
    path = photo(tmp_path / name, place=not name.endswith("tiff"), **more)  # (Pillow writes no place into a TIFF)
    assert pictures.where_taken(path) != name.endswith("tiff") and b"PhoneMaker" in path.read_bytes()
    new, _ = pictures.change(path, strip=True)
    left = new.read_bytes()
    assert not pictures.where_taken(new) and b"PhoneMaker" not in left and b"2026:12:24" not in left and b"HiddenWords" not in left
    with Image.open(path) as a, Image.open(new) as b:
        assert a.convert("RGB").tobytes() == b.convert("RGB").tobytes() or name.endswith("webp")  # the picture itself, point for point


@pytest.mark.parametrize("orientation", range(1, 9))
def test_only_the_place_goes_however_the_camera_was_held(tmp_path, orientation):
    """2.10.1: a photo taken upright was packed anew, and lost a little."""
    path = photo(tmp_path / "a.jpg", orientation=orientation)
    new, told = pictures.change(path, strip=True)
    with Image.open(path) as a, Image.open(new) as b:
        assert a.tobytes() == b.tobytes() and a.size == b.size  # point for point, as the camera lay
        up, now = ImageOps.exif_transpose(a), ImageOps.exif_transpose(b)
        assert up.size == now.size and up.tobytes() == now.tobytes()  # and it is seen as before
        assert dict(b.getexif()) == ({0x0112: orientation} if orientation > 1 else {}) and not b.info.get("comment")
        assert told.startswith(f"{up.width}x{up.height}, ") and f"was {up.width}x{up.height}, " in told
    left = new.read_bytes()
    scan = path.read_bytes()
    assert left[left.rindex(b"\xff\xda"):] == scan[scan.rindex(b"\xff\xda"):] and not pictures.where_taken(new) and b"PhoneMaker" not in left and b"2026:12:24" not in left
    again, _ = pictures.change(new, strip=True)
    assert again.read_bytes() == left


def test_a_jpg_that_lies_is_still_set_upright_when_a_jpg_is_wanted(tmp_path):
    new, _ = pictures.change(photo(tmp_path / "a.jpg", orientation=6), to="jpg")
    with Image.open(new) as out:
        assert out.size == (300, 400) and out.getexif().get(0x0112, 1) == 1


def phone(path, data=PHONE):
    path.write_bytes(data)
    return path


def test_a_photo_of_an_iphone_becomes_a_jpg(tmp_path):
    path = phone(tmp_path / "IMG_0001.HEIC")
    new, told = pictures.change(path, to="jpg")
    assert new.name == "IMG_0001.jpg" and told.startswith("48x64, ") and "was 48x64, " in told and path.read_bytes() == PHONE
    with Image.open(new) as out:
        assert out.format == "JPEG" and near(out.getpixel((44, 32)), RED) and near(out.getpixel((10, 32)), BLUE) and out.info["icc_profile"]
        assert out.getexif().get(0x0112, 1) == 1 and out.getexif()[0x010F] == "PhoneMaker"
    assert pictures.where_taken(new)  # nobody asked for that to go
    bare, _ = pictures.change(path, strip=True)
    assert bare.name == "IMG_0001 (위치 지움).jpg" and not pictures.where_taken(bare) and b"PhoneMaker" not in bare.read_bytes()
    with Image.open(pictures.change(path, "50%")[0]) as out:
        assert out.format == "JPEG" and out.size == (24, 32)
    with Image.open(pictures.change(path, turn=90, to="png")[0]) as out:
        assert out.size == (64, 48) and near(out.getpixel((32, 44)), RED)


def test_a_heic_named_jpg_an_avif_and_one_that_can_be_seen_through(tmp_path):
    with Image.open(pictures.change(phone(tmp_path / "b.jpg"), strip=True)[0]) as out:
        assert out.format == "JPEG" and out.size == (48, 64)
    with Image.open(pictures.change(phone(tmp_path / "c.heic", SEEN_THROUGH), "50%")[0]) as out:
        assert out.format == "PNG" and out.size == (32, 24) and out.getpixel((16, 2))[3] == 0 and near(out.getpixel((16, 20)), BLUE)
    photo(tmp_path / "d.avif", orientation=6)
    new, _ = pictures.change(tmp_path / "d.avif", to="jpg")
    with Image.open(new) as out:
        assert out.size == (300, 400) and near(out.getpixel((290, 200)), RED) and out.getexif().get(0x0112, 1) == 1 and pictures.where_taken(new)


def test_what_reads_phone_photos_may_die_or_be_missing(tmp_path, monkeypatch):
    path = phone(tmp_path / "a.heic")
    for cut in (13, 200, len(PHONE) - 40):
        with pytest.raises(ValueError, match="damaged"):
            pictures.change(phone(tmp_path / "cut.heic", PHONE[:cut]), to="jpg")
    with pytest.raises(ValueError, match="damaged"):
        pictures.change(phone(tmp_path / "deadly.heic", DEADLY), to="jpg")  # and we are still here
    with pytest.raises(ValueError, match="has 2 pictures"):
        pictures.change(phone(tmp_path / "two.heic", TWO), to="jpg")

    def ends(code, out=b""):
        monkeypatch.setattr(pictures.subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=code, stdout=out))
    for code, out in ((-11, b""), (0xC0000005, b"half"), (1, b""), (0, b""), (0, b"[]\n"), (0, b'{"frames": 1, "mode": "RGB", "size": [9, 9]}\nshort')):
        ends(code, out)
        with pytest.raises(ValueError, match="damaged"):
            pictures.change(path, to="jpg")
    ends(3)
    with pytest.raises(ValueError, match="HEIC.*installed.*높은 호환성"):
        pictures.change(path, to="jpg")

    def slow(*a, **k):
        raise subprocess.TimeoutExpired("python", 120)
    monkeypatch.setattr(pictures.subprocess, "run", slow)
    with pytest.raises(ValueError, match="two minutes"):
        pictures.change(path, to="jpg")
    assert not list(tmp_path.glob("*.jpg"))


def test_a_second_picture_behind_the_photo_goes_too_and_a_progressive_one_is_read_to_its_end(tmp_path):
    first, second = photo(tmp_path / "1.jpg", progressive=True), photo(tmp_path / "2.jpg")
    both = tmp_path / "both.jpg"
    both.write_bytes(first.read_bytes() + second.read_bytes())
    new, _ = pictures.change(both, strip=True)
    with Image.open(first) as a, Image.open(new) as b:
        assert a.tobytes() == b.tobytes() and b"PhoneMaker" not in new.read_bytes()
    with pytest.raises(ValueError, match="already"):
        pictures.change(first, to="jpeg")
    with pytest.raises(ValueError, match="damaged"):
        pictures._bare_jpeg(b"\xff\xd8nonsense")


def test_what_can_be_seen_through_gets_white_behind_it_in_a_jpg(tmp_path):
    img = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    img.paste((255, 0, 0, 255), (0, 0, 20, 40))
    img.save(tmp_path / "로고.png")
    with Image.open(pictures.change(tmp_path / "로고.png", to="jpg")[0]) as out:
        assert out.mode == "RGB" and near(out.getpixel((35, 20)), (255, 255, 255)) and near(out.getpixel((5, 20)), RED)
    with Image.open(pictures.change(tmp_path / "로고.png", "50%")[0]) as out:
        assert out.mode == "RGBA" and out.getpixel((18, 10))[3] == 0


def test_every_kind_can_be_made_of_every_mode(tmp_path):
    for mode in ("1", "L", "LA", "P", "RGB", "RGBA", "CMYK", "I;16"):
        path = tmp_path / f"{mode.replace(';', '')}.tiff"
        Image.new(mode, (60, 40)).save(path)
        for kind in pictures._SAVES:
            new, _ = pictures.change(path, "50%", kind)
            if kind != "pdf":
                with Image.open(new) as out:
                    assert out.size == (30, 20), (mode, kind)


def test_no_more_bytes_than_said(tmp_path):
    noise = Image.effect_noise((900, 700), 90).convert("RGB")
    for name in ("a.jpg", "a.png"):
        noise.save(tmp_path / name)
        new, _ = pictures.change(tmp_path / name, "60KB")
        assert new.stat().st_size <= 60_000
    with pytest.raises(ValueError, match="that small"):
        pictures.change(tmp_path / "a.png", "0.1kb")


def test_what_cannot_be_opened_is_said_in_words(tmp_path):
    (tmp_path / "a.heic").write_bytes(b"....ftypheic")
    (tmp_path / "b.jpg").write_bytes(b"no picture")
    frames = [Image.new("RGB", (10, 10), c) for c in ("red", "green", "blue")]
    frames[0].save(tmp_path / "c.gif", save_all=True, append_images=frames[1:])
    whole = io.BytesIO()
    Image.new("RGB", (300, 300), "red").save(whole, "PNG")
    (tmp_path / "d.png").write_bytes(whole.getvalue()[:200])
    for name, why in (("a.heic", "damaged"), ("b.jpg", "no picture"), ("c.gif", "moves"), ("d.png", "damaged")):
        with pytest.raises(ValueError, match=why):
            pictures.change(tmp_path / name, "50%")
    with pytest.raises(ValueError, match="what is to be done"):
        pictures.change(tmp_path / "b.jpg")
    assert sorted(p.name for p in tmp_path.glob("*.*")) == ["a.heic", "b.jpg", "c.gif", "d.png"]


@pytest.mark.parametrize("said,want", [
    ("여행.jpg 절반으로 줄여줘", {"size": "절반"}), ("여행 사진.png 가로 800으로 줄여 주세요", {"size": "가로800"}), ("a.jpg를 2MB 이하로 줄여줘", {"size": "2MB"}),
    ("a.jpg 용량 줄여줘", {"size": "small"}), ("a.jpg 작게 해줘", {"size": "small"}), ("a.png를 jpg로 바꿔줘", {"to": "jpg"}), ("a.jpg PDF로 만들어줘", {"to": "pdf"}),
    ("a.jpg 오른쪽으로 돌려줘", {"turn": 90}), ("a.jpg 왼쪽으로 돌려줘", {"turn": 270}), ("a.jpg 위치 정보 지워줘", {"strip": True}), ("a.jpg에서 촬영정보 빼줘", {"strip": True}),
])
def test_said_in_one_sentence(said, want):
    got = pictures.asked(said)
    assert got and {**{"size": "", "to": "", "turn": 0, "strip": False}, **want} == {k: v for k, v in got.items() if k != "files"} and len(got["files"]) == 1


@pytest.mark.parametrize("said", ["이 사진 줄여줘", "a.jpg 지워줘", "a.jpg 보내줘", "a.jpg 줄이고 메일로 보내줘", "글자를 줄여줘", "a.pdf 오른쪽으로 돌려줘", "a.jpg 300%로 줄여줘"])
def test_anything_else_is_not_taken(said):
    assert pictures.asked(said) is None


def test_by_word_and_taken_back(desk, home):  # noqa: F811
    t, *_ = desk(E("x", "Text"))
    path = photo(home.at / "여행.jpg")
    r = Reflex(t, (0, 0))
    label, do = r._everyday("여행.jpg 절반으로 줄여줘")
    new = home.at / "여행 (작게).jpg"
    assert label == "사진 바꾸기" and do().startswith("made 여행 (작게).jpg (200x150") and new.exists()
    assert "put back 1" in r._key("ctrl+z", 1)
    assert not new.exists() and path.exists()


def test_a_whole_folder_goes_into_one_of_its_own(desk, home):  # noqa: F811
    t, *_ = desk(E("x", "Text"))
    trip = home.at / "제주"
    trip.mkdir()
    for n in range(3):
        photo(trip / f"{n}.jpg")
    phone(trip / "x.heic")
    phone(trip / "y.heic", PHONE[:300])
    (trip / "글.txt").write_text("no picture", encoding="utf-8")
    said = t.change_picture(["제주"], size="100", strip=True)
    assert "made 0 (작게).jpg (100x75" in said and "Not done (1)" in said and "y.heic" in said and "as they were" in said
    made = sorted((trip / "바꾼 사진").iterdir())
    assert len(made) == 4 and not any(pictures.where_taken(p) for p in made)
    t.undo_last()
    assert not (trip / "바꾼 사진").exists() and len(list(trip.iterdir())) == 6
    assert t.change_picture(["없는.jpg"], size="50%").startswith("Error: no f") and t.change_picture(["0.jpg"], size="크게").startswith("Error: what size")


def test_a_stop_ends_it_and_what_is_made_can_still_be_taken_back(desk, home, monkeypatch):  # noqa: F811
    t, *_ = desk(E("x", "Text"))
    paths = [str(photo(home.at / f"{n}.jpg")) for n in range(4)]
    real = pictures.change

    def one(*args):
        t.rt.guard.request_stop() if args[0].stem == "1" else None
        return real(*args)
    monkeypatch.setattr(pictures, "change", one)
    said = t.change_picture(paths, size="50%")
    assert "stopped" in said and len(list(home.at.glob("*작게*"))) == 2
    assert files.undo().startswith("put back 2")


def test_in_guide_mode_nothing_is_made(desk, home):  # noqa: F811
    t, *_ = desk(E("x", "Text"))
    t.mode = lambda: "guide"
    photo(home.at / "a.jpg")
    assert t.change_picture(["a.jpg"], size="50%").startswith("Guide mode") and len(list(home.at.iterdir())) == 1
