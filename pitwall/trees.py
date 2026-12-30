"""Boosted trees as plain number arrays.

LightGBM trains the trees. Afterwards they are turned into arrays, and only the arrays are stored and used. No model file is ever given
to LightGBM, so a crafted file cannot reach the fault in its native reader (CVE-2026-92786). LightGBM is needed for training only.
"""
import numpy as np


class Trees:
    """Answers like the model it was made from: `predict`, and `predict_proba` for a chance."""

    def __init__(self, booster):
        model = booster.dump_model()
        objective = model["objective"].split()[0]
        if model["num_tree_per_iteration"] != 1 or model["average_output"] or objective not in ("binary", "regression") or (objective == "binary" and "sigmoid:1" not in model["objective"].split()):
            raise ValueError(f"Trees cannot hold this kind of model: {model['objective']}")
        self.chance, self.inputs = objective == "binary", model["max_feature_idx"] + 1
        feature, threshold, child, value, self.roots, depth = [], [], [], [], [], 0

        def add(node, level):
            """Number of the node. A leaf points at itself, so that all cars can take the same number of steps."""
            nonlocal depth
            depth, me = max(depth, level), len(feature)
            feature.append(0)
            threshold.append(np.inf)
            child.append([me, me])
            value.append(node.get("leaf_value", 0.))
            if "split_feature" in node:
                if node["decision_type"] != "<=" or node["missing_type"] != "None":
                    raise ValueError("Trees knows splits by size only, without rules for missing values")
                feature[me], threshold[me], value[me] = node["split_feature"], node["threshold"], 0.
                child[me] = [add(node["left_child"], level + 1), add(node["right_child"], level + 1)]
            return me

        for tree in model["tree_info"]:
            self.roots.append(add(tree["tree_structure"], 0))
        self.depth, self.roots = depth, np.array(self.roots, "i4")
        self.feature, self.threshold = np.array(feature, "i4"), np.array(threshold, "f8")
        self.child, self.value = np.array(child, "i4").ravel(), np.array(value, "f8")

    def raw(self, x):
        x = np.asarray(x, "f8")
        if x.ndim != 2 or x.shape[1] != self.inputs:
            raise ValueError(f"The trees need {self.inputs} inputs, not {x.shape}")
        x = np.where(np.isnan(x), 0., x)  # what LightGBM does for these trees
        out = np.zeros(len(x))
        for low in range(0, len(x), 4096):
            part = x[low:low + 4096]
            flat, row = part.ravel(), np.arange(len(part)) * self.inputs
            node = np.repeat(self.roots[:, None], len(part), 1)
            for _ in range(self.depth):
                node = self.child[2 * node + (flat[row + self.feature[node]] > self.threshold[node])]
            out[low:low + 4096] = np.add.reduce(self.value[node], 0)
        return out

    def predict(self, x, **_):
        return 1 / (1 + np.exp(-self.raw(x))) if self.chance else self.raw(x)

    def predict_proba(self, x):
        p = self.predict(x)
        return np.column_stack([1 - p, p])


def plain(model):
    """Arrays from a trained LightGBM model, whichever of its two interfaces made it."""
    return Trees(getattr(model, "booster_", model))
