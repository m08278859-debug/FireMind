import base64
import json
import tempfile
import unittest
from pathlib import Path

from blockbench_export import (
    BONES,
    BOXES,
    MAX_ANIMATION_SECONDS,
    build_blockbench_document,
    write_blockbench_animation,
)


def sample_payload(duration=1.0, count=3):
    bone_rest = {
        name: {
            "head": [0.0, 0.0, float(index) * 0.1],
            "tail": [0.0, 0.0, float(index) * 0.1 + 0.2],
        }
        for index, name in enumerate(BONES)
    }
    samples = []
    for index in range(count):
        sample_time = duration * index / (count - 1)
        transforms = {
            name: {
                "rotation_degrees": [float(index * 3), 0.0, float(index * 2)],
                "position": [0.0, 0.0, 0.0],
            }
            for name in BONES
        }
        if index:
            # Values here are already parent-relative Blockbench pixel offsets.
            transforms["root"]["position"] = [
                1.45 * index, 4.35 * index, -2.9 * index
            ]
        samples.append({"time": sample_time, "bones": transforms})
    return {
        "schema": "firemotion.blockbench.motion.v1",
        "duration_seconds": duration,
        "bone_rest": bone_rest,
        "samples": samples,
    }


class BlockbenchExportTests(unittest.TestCase):
    def test_builds_native_blockbench_file_with_rig_animation_and_texture(self):
        document = build_blockbench_document(sample_payload())
        self.assertEqual(document["meta"]["format_version"], "5.0")
        self.assertEqual(document["meta"]["model_format"], "free")
        self.assertEqual(len(document["groups"]), len(BONES))
        self.assertEqual(len(document["elements"]), len(BOXES))
        self.assertEqual(len(document["animations"]), 1)
        animation = document["animations"][0]
        self.assertEqual(animation["length"], 1.0)
        self.assertEqual(set(animation["animators"]), {group["uuid"] for group in document["groups"]})
        for animator in animation["animators"].values():
            rotations = [kf for kf in animator["keyframes"] if kf["channel"] == "rotation"]
            self.assertEqual(len(rotations), 3)
            self.assertEqual([kf["time"] for kf in rotations], [0.0, 0.5, 1.0])
        root_children = document["outliner"][0]["children"]
        self.assertTrue(root_children)
        self.assertEqual(document["elements"][0]["type"], "cube")
        for element in document["elements"]:
            self.assertEqual(set(element["faces"]), {"north", "east", "south", "west", "up", "down"})
            self.assertTrue(all(face["texture"] == 0 for face in element["faces"].values()))
        source = document["textures"][0]["source"]
        self.assertTrue(base64.b64decode(source.split(",", 1)[1]).startswith(b"\x89PNG\r\n\x1a\n"))

    def test_root_motion_is_exported_as_position_keyframes(self):
        document = build_blockbench_document(sample_payload())
        root_uuid = next(group["uuid"] for group in document["groups"] if group["name"] == "root")
        root_tracks = document["animations"][0]["animators"][root_uuid]["keyframes"]
        position_keys = [kf for kf in root_tracks if kf["channel"] == "position"]
        self.assertEqual(len(position_keys), 3)
        self.assertEqual(
            [
                position_keys[-1]["data_points"][0][axis]
                for axis in ("x", "y", "z")
            ],
            [2.9, 8.7, -5.8],
        )

    def test_all_bone_motion_is_relative_and_bounded_for_blockbench_viewport(self):
        payload = sample_payload()
        positions = (
            [250.0, -400.0, 900.0],
            [270.0, -380.0, 920.0],
            [1000.0, -1400.0, 1400.0],
        )
        for sample, position in zip(payload["samples"], positions):
            for bone_name in BONES:
                sample["bones"][bone_name]["position"] = list(position)

        document = build_blockbench_document(payload)
        for bone_name in ("root", "spine", "head", "upper_arm.L"):
            bone_uuid = next(
                group["uuid"] for group in document["groups"] if group["name"] == bone_name
            )
            keys = [
                keyframe
                for keyframe in document["animations"][0]["animators"][bone_uuid]["keyframes"]
                if keyframe["channel"] == "position"
            ]
            self.assertEqual(len(keys), 3)
            values = [
                [point[axis] for axis in ("x", "y", "z")]
                for key in keys
                for point in key["data_points"]
            ]
            self.assertEqual(values[0], [0.0, 0.0, 0.0])
            self.assertEqual(values[1], [20.0, 20.0, 20.0])
            self.assertEqual(values[2], [64.0, -64.0, 64.0])

    def test_rejects_animation_longer_than_blockbench_export_limit(self):
        with self.assertRaises(ValueError):
            build_blockbench_document(sample_payload(duration=MAX_ANIMATION_SECONDS + 0.1))

    def test_rejects_missing_bone_data(self):
        payload = sample_payload()
        payload["bone_rest"].pop("head")
        with self.assertRaises(ValueError):
            build_blockbench_document(payload)

    def test_rejects_duplicate_or_unordered_sample_times(self):
        payload = sample_payload()
        payload["samples"][1]["time"] = payload["samples"][0]["time"]
        with self.assertRaises(ValueError):
            build_blockbench_document(payload)

    def test_rejects_incomplete_ending_pose(self):
        payload = sample_payload()
        payload["samples"][-1]["time"] = 0.5
        with self.assertRaises(ValueError):
            build_blockbench_document(payload)

    def test_writes_valid_native_bbmodel_file(self):
        with tempfile.TemporaryDirectory() as directory:
            motion = Path(directory) / "motion.json"
            target = Path(directory) / "character.bbmodel"
            motion.write_text(json.dumps(sample_payload()), encoding="utf-8")
            metadata = write_blockbench_animation(motion, target)
            parsed = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(metadata["bone_count"], len(BONES))
            self.assertGreater(metadata["keyframe_count"], 0)
            self.assertEqual(parsed["meta"]["model_format"], "free")
            self.assertFalse(metadata["models_download_to_phone"])


if __name__ == "__main__":
    unittest.main()
