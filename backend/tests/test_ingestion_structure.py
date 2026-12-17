from backend.app.services.ingestion.structure import Block, build_blocks


def kinds(blocks):
    return [(block.kind, block.text) for block in blocks]


def test_blank_lines_separate_paragraphs():
    blocks = build_blocks([(1, "First paragraph here.\n\nSecond paragraph here.")])

    assert kinds(blocks) == [
        ("paragraph", "First paragraph here."),
        ("paragraph", "Second paragraph here."),
    ]


def test_soft_wrapped_lines_are_joined_with_a_space():
    text = "This sentence wraps across\nseveral physical lines in\nthe extracted text."

    blocks = build_blocks([(1, text)])

    assert kinds(blocks) == [
        (
            "paragraph",
            "This sentence wraps across several physical lines in "
            "the extracted text.",
        )
    ]


def test_hyphenated_line_break_is_joined_without_removing_the_hyphen():
    blocks = build_blocks([(1, "a well-\nknown framework")])

    assert kinds(blocks) == [("paragraph", "a well-known framework")]


def test_markdown_style_heading_is_detected():
    blocks = build_blocks([(1, "## Install steps\n\nRun the installer first.")])

    assert kinds(blocks) == [
        ("heading", "Install steps"),
        ("paragraph", "Run the installer first."),
    ]


def test_numbered_headings_are_detected():
    text = "2.1 Scope of work\nThe scope covers the API only."

    blocks = build_blocks([(1, text)])

    assert kinds(blocks) == [
        ("heading", "2.1 Scope of work"),
        ("paragraph", "The scope covers the API only."),
    ]


def test_all_caps_lines_are_headings():
    blocks = build_blocks([(1, "OVERVIEW\nThe service stores records.")])

    assert blocks[0] == Block("heading", "OVERVIEW", 1)


def test_title_case_heading_is_detected_after_a_sentence_end():
    text = "The first part ends here.\nDatabase Configuration\nSet the host name."

    blocks = build_blocks([(1, text)])

    assert [block.kind for block in blocks] == [
        "paragraph",
        "heading",
        "paragraph",
    ]
    assert blocks[1].text == "Database Configuration"


def test_title_case_inside_a_sentence_is_not_a_heading():
    text = "We deploy to the Production\nEnvironment every Friday."

    blocks = build_blocks([(1, text)])

    assert [block.kind for block in blocks] == ["paragraph"]


def test_sentences_are_not_headings():
    blocks = build_blocks([(1, "This is a normal sentence.")])

    assert [block.kind for block in blocks] == ["paragraph"]


def test_list_items_keep_their_own_lines_in_one_block():
    text = "Steps:\n- install the package\n- configure the host\n- start it"

    blocks = build_blocks([(1, text)])

    assert [block.kind for block in blocks] == ["paragraph", "paragraph"]
    assert blocks[1].text == (
        "- install the package\n- configure the host\n- start it"
    )


def test_page_numbers_are_recorded_per_block():
    blocks = build_blocks(
        [(1, "Page one text."), (2, ""), (3, "Page three text.")]
    )

    assert [block.page_number for block in blocks] == [1, 3]


def test_paragraphs_are_not_merged_across_pages():
    blocks = build_blocks([(1, "Ends without a stop"), (2, "continues here.")])

    assert len(blocks) == 2


def test_short_sentence_line_ends_its_paragraph_without_a_blank_line():
    text = (
        "A long first line that runs close to the right margin of the page,\n"
        "and then ends the paragraph here.\n"
        "Next paragraph starts on a new line and continues across the margin."
    )

    blocks = build_blocks([(1, text)])

    assert len(blocks) == 2


def test_empty_input_produces_no_blocks():
    assert build_blocks([]) == []
    assert build_blocks([(1, "")]) == []
