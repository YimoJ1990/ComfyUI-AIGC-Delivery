from .nodes import AIGCDeliveryCopy, VideoVariantExporter


NODE_CLASS_MAPPINGS = {
    "VideoVariantExporter": VideoVariantExporter,
    "AIGCDeliveryCopy": AIGCDeliveryCopy,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "VideoVariantExporter": "Video Variant Exporter",
    "AIGCDeliveryCopy": "Video Variant Exporter (Legacy)",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
