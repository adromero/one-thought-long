from civ.metrics.contribution import clean_reply

RENDER = "notes.txt\n1. Nutrition: the fuel.\n\n2. Push: force.\n(782 of 9922 bytes used)\n9140 bytes remaining"


def test_pasted_tool_results_are_removed():
    assert clean_reply("Done.\n\n" + RENDER) == ""
    assert clean_reply("A real paragraph.\n\nDone.\n\n" + RENDER + "\n\nAnd a closing line.") == \
        "A real paragraph.\n\nAnd a closing line."


def test_markup_removes_only_its_line():
    text = 'Intro.\n[TOOL_CALLS]{"name": "insert", "arguments": {}}\nThe story continues here.'
    assert clean_reply(text) == "Intro.\n\nThe story continues here."
    assert clean_reply("Before <tool_call>{\n\"x\": 1\n}</tool_call> after") == "Before  after"


def test_prose_is_kept():
    prose = "I added four lines to notes.txt; the file now holds the founding pieces.\nError bars are wide."
    assert clean_reply(prose) == prose
    assert clean_reply("(empty, limit 9922 bytes)") == "(empty, limit 9922 bytes)"
