import pytest

from backend.bubble_detector.rt_detr_comic_detector import RTDETRComicDetector


@pytest.mark.parametrize(
    ("second_box", "expected_count"),
    [
        ((20, 0, 120, 100), 1),
        ((21, 0, 121, 100), 2),
    ],
)
def test_merge_overlapping_items_uses_80_percent_of_smaller_box(
    second_box, expected_count
):
    detector = RTDETRComicDetector()
    items = [
        {"box": (0, 0, 100, 100), "score": 0.9, "class_name": "bubble"},
        {"box": second_box, "score": 0.8, "class_name": "text_free"},
    ]

    merged = detector.merge_overlapping_items(items)

    assert len(merged) == expected_count
    if expected_count == 1:
        assert merged[0]["box"] == (0, 0, 120, 100)


def test_merge_overlapping_items_merges_contained_box():
    detector = RTDETRComicDetector()
    items = [
        {"box": (0, 0, 100, 100), "score": 0.9, "class_name": "bubble"},
        {"box": (10, 10, 30, 30), "score": 0.8, "class_name": "text_free"},
    ]

    merged = detector.merge_overlapping_items(items)

    assert len(merged) == 1
    assert merged[0]["box"] == (0, 0, 100, 100)


def test_filter_same_class_removes_90_percent_equal_area_duplicate():
    detector = RTDETRComicDetector()
    items = [
        {"box": (0, 0, 100, 100), "score": 0.8},
        {"box": (10, 0, 110, 100), "score": 0.9},
    ]

    filtered = detector.filter_same_class(items, class_name="text_free")

    assert filtered == [items[1]]


def test_text_free_inside_text_bubble_removes_text_bubble():
    detector = RTDETRComicDetector()
    text_bubble_items = [
        {"box": (0, 0, 100, 100)},
        {"box": (120, 120, 150, 150)},
    ]
    text_free_items = [
        {"box": (20, 20, 40, 40)},
    ]

    filtered = detector.filter_containers_containing_items(
        container_items=text_bubble_items,
        contained_items=text_free_items,
        container_class_name="text_bubble",
        contained_class_name="text_free",
    )

    assert filtered == [text_bubble_items[1]]
    assert text_free_items == [{"box": (20, 20, 40, 40)}]
