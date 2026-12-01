from .nodes import AIGCDeliveryCopy, SaveProvenanceCSV, VideoVariantExporter


NODE_CLASS_MAPPINGS = {
    "VideoVariantExporter": VideoVariantExporter,
    "SaveProvenanceCSV": SaveProvenanceCSV,
    "AIGCDeliveryCopy": AIGCDeliveryCopy,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "VideoVariantExporter": "Video Variant Exporter",
    "SaveProvenanceCSV": "Save Provenance Report",
    "AIGCDeliveryCopy": "Video Variant Exporter (Legacy)",
}

WEB_DIRECTORY = "./web"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
