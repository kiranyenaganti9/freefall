from io import BytesIO
from PIL import Image, ImageDraw
import pytest
from freefall.commands import parse_line
from freefall.types import Frame
from freefall.server.dispatch import revalidated_click_frame, stale


def frame(t, seq, change=None, display=1):
    im = Image.new("RGB", (400, 300), "white")
    ImageDraw.Draw(im).rectangle((180, 130, 220, 170), fill="blue")
    if change:
        ImageDraw.Draw(im).rectangle(change, fill="red")
    out = BytesIO()
    im.save(out, "PNG")
    return Frame(out.getvalue(), 400, 300, t, seq=seq, meta={"display": display})


@pytest.mark.parametrize("verb", ["click", "double"])
def test_stationary_neighborhood_is_revalidated_in_latest_frame(verb):
    old, new = frame(1, 1), frame(3, 2, (0, 0, 20, 20))
    cmd = parse_line(f"{verb} 200 150")
    assert not stale(cmd, old, new, 3.1)
    assert revalidated_click_frame(cmd, old, new, 3.1) is new


@pytest.mark.parametrize("change", [(195, 145, 205, 155), (240, 150, 250, 160)])
def test_changed_target_or_surroundings_keep_original_guard(change):
    old, new = frame(1, 1), frame(3, 2, change)
    assert revalidated_click_frame(parse_line("click 200 150"), old, new, 3.1) is old


def test_old_latest_display_changes_and_drags_are_not_reanchored():
    old, new = frame(1, 1), frame(3, 2)
    cmd = parse_line("click 200 150")
    assert revalidated_click_frame(cmd, old, new, 4) is old
    assert revalidated_click_frame(cmd, old, frame(3, 2, display=2), 3.1) is old
    assert revalidated_click_frame(parse_line("drag 200 150 210 160"), old, new, 3.1) is old
    new.jpeg = b"not an image"
    assert revalidated_click_frame(cmd, old, new, 3.1) is old


def test_complete_button_validation_excludes_unrelated_caret():
    old, new = frame(1, 1), frame(3, 2, (240, 150, 250, 160))
    cmd = parse_line("click 200 150")
    button = {"role": "AXButton", "x": 180, "y": 130, "w": 41, "h": 41}
    assert revalidated_click_frame(cmd, old, new, 3.1, bounds=button) is new
    assert revalidated_click_frame(cmd, old, frame(3, 2, (195, 145, 205, 155)), 3.1, bounds=button) is old
    assert revalidated_click_frame(cmd, old, new, 3.1, bounds={**button, "role": "AXSecureTextField"}) is old
    assert revalidated_click_frame(cmd, old, new, 3.1, bounds={**button, "x": 250}) is old
