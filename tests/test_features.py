from pandas.testing import assert_frame_equal

from src.features import parse_multi_value_cell, transform_features


def test_parse_multi_value_cell_extracts_a_single_mapping():
    assert parse_multi_value_cell('{"name": "Drama"}') == ["drama"]


def test_train_and_inference_transforms_match(trained_artifacts):
    artifact_path, movies, expected = trained_artifacts
    result = transform_features(movies, artifacts_dir=artifact_path)
    assert_frame_equal(result, expected)


def test_unseen_category_and_observed_revenue_do_not_change_features(trained_artifacts):
    artifact_path, movies, _ = trained_artifacts
    regular = movies.iloc[:1].assign(genres=[[]])
    unseen = regular.assign(genres=[["unseen category"]], revenue=10**9, high_revenue=1)
    assert_frame_equal(
        transform_features(regular, artifacts_dir=artifact_path),
        transform_features(unseen, artifacts_dir=artifact_path),
    )
