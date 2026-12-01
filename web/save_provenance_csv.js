import { api } from "../../scripts/api.js";
import { app } from "../../scripts/app.js";

app.registerExtension({
    name: "VideoVariantExporter.SaveProvenanceCSV",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "SaveProvenanceCSV") return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function (...args) {
            const result = onNodeCreated?.apply(this, args);
            this.addWidget("button", "Download Report", null, () => {
                const file = app.nodeOutputs[this.id]?.files?.[0];
                if (file?.type !== "output") return;

                const query = new URLSearchParams({
                    filename: file.filename,
                    subfolder: file.subfolder,
                    type: file.type,
                });
                const link = document.createElement("a");
                link.href = api.apiURL(`/view?${query}`);
                link.download = file.filename;
                link.click();
            }, { serialize: false });
            return result;
        };
    },
});
