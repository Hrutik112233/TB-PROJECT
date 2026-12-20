import pytest

from tbml.metrics import binary_metrics, patients_in_multiple_splits


def test_false_negative_rate_is_reported():
    y = [1, 1, 1, 1, 0, 0, 0, 0]
    s = [0.9, 0.8, 0.2, 0.1, 0.1, 0.3, 0.2, 0.05]
    m = binary_metrics(y, s, threshold=0.5)
    assert m["sensitivity"] == pytest.approx(0.5)
    assert m["false_negative_rate"] == pytest.approx(0.5)
    assert m["false_negatives"] == 2
    assert m["specificity"] == pytest.approx(1.0)
    assert m["auroc"] == pytest.approx(0.75)  # 12 of 16 positive-negative pairs ordered correctly


def test_single_class_has_no_auroc():
    m = binary_metrics([1, 1], [0.9, 0.2], threshold=0.5)
    assert "auroc" not in m


def test_patient_leakage_detected():
    leaks = patients_in_multiple_splits(["a", "a", "b"], ["train", "test", "train"])
    assert leaks == ["a"]


def test_no_leakage_when_patients_are_disjoint():
    assert patients_in_multiple_splits(["a", "b"], ["train", "test"]) == []
