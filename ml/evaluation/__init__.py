"""CORE evaluation harness (numpy only). See docs/03-ai-and-data/EVALUATION_HARNESS.md."""
from .baselines import MajorityClassBaseline, PartitionLeakageError, Sample, TrainingCompositionBaseline
from .labels import ClassSpec, LabelSpace, label_space_from_mapping
from .semseg import (OTHER_PRED, OUT_OF_SET, SemSegEvaluator, ShapeMismatchError, aggregate_composition,
                     composition_errors, evaluate_fraction_predictions, to_json)

__all__ = [
    "ClassSpec", "LabelSpace", "label_space_from_mapping",
    "SemSegEvaluator", "ShapeMismatchError", "composition_errors", "aggregate_composition",
    "evaluate_fraction_predictions", "to_json", "OTHER_PRED", "OUT_OF_SET",
    "Sample", "MajorityClassBaseline", "TrainingCompositionBaseline", "PartitionLeakageError",
]
HARNESS_VERSION = "eval-harness-0.1"
