"""GR00T N1.7 image augmentation WITHOUT letterbox padding, for Isaac-GR00T parity.

FluxVLA's native N1.7 port (fluxvla/transforms/groot_n17_albumentations.py:139,149 @ 3fe5d10)
hard-codes `LetterBoxPad()` in both the train and eval transforms, i.e. the upstream
Isaac-GR00T behaviour before commit f72a861 (2026-06-18) made it optional and off by
default. Our Isaac-GR00T N1.7 baseline was trained with `letter_box_transform=False`
(processor_config.json), so a 640x480 view reaches Qwen3-VL as 256x340 (88 vision tokens)
there, but as a 256x256 letterboxed square (64 tokens) through FluxVLA. For framework
parity the FluxVLA arm uses this transform in BOTH training and inference.

The op list mirrors Isaac-GR00T's gr00t/model/gr00t_n1d7/image_augmentations.py
build_image_transformations(letter_box_transform=False) exactly.
"""
from __future__ import annotations

import importlib
from typing import Any, Dict, Optional

import albumentations as A
import cv2

from fluxvla.engines import TRANSFORMS
from fluxvla.transforms.groot_n17_albumentations import (FractionalCenterCrop,
                                                         FractionalRandomCrop)
from fluxvla.transforms.qwen_vl_action_inputs import GrootN17ImageAugmentation

# Looked up at call time on the parent's module, so this class resolves processor kwargs with
# exactly the function GrootN17ImageAugmentation.__init__ uses.
_PARENT_MODULE = importlib.import_module('fluxvla.transforms.qwen_vl_action_inputs')


def build_image_transformations_no_letterbox(image_target_size, image_crop_size,
                                             random_rotation_angle, color_jitter_params,
                                             shortest_image_edge, crop_fraction):
    fraction = crop_fraction
    if fraction is None:
        fraction = image_crop_size[0] / image_target_size[0]
    max_size = shortest_image_edge if shortest_image_edge is not None else image_target_size[0]
    train_ops = [
        A.SmallestMaxSize(max_size=max_size, interpolation=cv2.INTER_AREA),
        FractionalRandomCrop(crop_fraction=fraction),
        A.SmallestMaxSize(max_size=max_size, interpolation=cv2.INTER_AREA),
    ]
    if random_rotation_angle is not None and random_rotation_angle != 0:
        train_ops.append(A.Rotate(limit=random_rotation_angle, p=1.0))
    if color_jitter_params is not None:
        train_ops.append(A.ColorJitter(**color_jitter_params, p=1.0))
    eval_transform = A.Compose([
        A.SmallestMaxSize(max_size=max_size, interpolation=cv2.INTER_AREA),
        FractionalCenterCrop(crop_fraction=fraction),
        A.SmallestMaxSize(max_size=max_size, interpolation=cv2.INTER_AREA),
    ])
    return A.ReplayCompose(train_ops, p=1.0), eval_transform


@TRANSFORMS.register_module()
class GrootN17ImageAugmentationNoLetterbox(GrootN17ImageAugmentation):
    """GrootN17ImageAugmentation with the albumentations path rebuilt without LetterBoxPad."""

    def __init__(
        self,
        processor_path: Optional[str] = None,
        embodiment_tag: str = 'LIBERO_PANDA',
        image_key: str = 'images',
        output_image_key: str = 'images',
        train_mode: bool = True,
        processor_kwargs: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(processor_path=processor_path, embodiment_tag=embodiment_tag,
                         image_key=image_key, output_image_key=output_image_key,
                         train_mode=train_mode, processor_kwargs=processor_kwargs)
        if not self.use_albumentations:
            raise ValueError("GrootN17ImageAugmentationNoLetterbox requires use_albumentations=True "
                             "(the torchvision path has no letterbox to remove)")
        # The parent does not keep its resolved processor kwargs, so resolve them the same way
        # (processor_path's processor_config merged with the inline kwargs) instead of reading
        # the raw inline kwargs, which a future processor_path could contradict.
        pk = _PARENT_MODULE.resolve_groot_n17_metadata(
            processor_path, embodiment_tag=embodiment_tag,
            **dict(processor_kwargs or {}))['processor_kwargs']
        self.train_image_transform, self.eval_image_transform = build_image_transformations_no_letterbox(
            pk.get("image_target_size"), pk.get("image_crop_size"), pk.get("random_rotation_angle"),
            pk.get("color_jitter_params"), pk.get("shortest_image_edge", 256), pk.get("crop_fraction", 0.95))
