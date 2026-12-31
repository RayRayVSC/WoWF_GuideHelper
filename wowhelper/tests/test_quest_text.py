"""Historical task availability cannot predict a current window."""
from pathlib import Path
import pytest

def render(key, **values):
    text=(Path(__file__).resolve().parents[1]/"data/npcmenu/ui_text.tsv").read_text("utf-8-sig")
    line,=[s for s in text.splitlines() if s.startswith(key+"\t")]
    return line.split("\t",1)[1].format(**values)

@pytest.mark.parametrize("why",["nts_questonly","nts_nointeract"])
def test_prompt_permits_either_result(why):
    reason=render(why)
    detail=render("detail_nothingtosay",why=reason)
    confirm=render("confirm_nothingtosay",why=reason)
    for page in (detail,confirm):
        assert reason in page and "\u9078\u4e2d\u672c\u4eba" in page
        assert "\u4e0d\u6703\u958b" not in page and "\u6c92\u4e8b" not in page
    if why=="nts_questonly":
        assert "\u820a\u7d00\u9304" in detail

def test_reached_is_distinct_from_unverified():
    reason=render("nts_questonly")
    ok=render("res_selected",name="1284",why=reason)
    miss=render("why_nothingtosay_what",name="297",reason=reason)
    assert "1284" in ok and "\u9019\u6b21\u6c92\u6709\u958b\u7a97" in ok and "\u4ecd\u7b97\u8d70\u5230" in ok
    assert "\u6c92\u9078\u4e2d297" in miss and "\u624d\u80fd\u78ba\u8a8d\u5230\u7ad9" in miss and "\u4ecd\u7b97\u8d70\u5230" not in miss
