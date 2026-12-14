import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

function element(tag, text, props = {}) {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    return Object.assign(el, props);
}

function button(label, onclick) {
    return element("button", label, { type: "button", onclick });
}

function panel(title, environment) {
    const dialog = element("dialog", "", { className: "byokey-assets" });
    dialog.setAttribute("aria-label", title);
    const header = element("header");
    header.append(element("strong", title), element("small", environment), button("Close", () => dialog.close()));
    const status = element("div", "", { role: "status" });
    dialog.append(header, status);
    document.body.append(dialog);
    dialog.addEventListener("close", () => dialog.remove(), { once: true });
    return { dialog, status };
}

async function request(action, body, signal) {
    const response = await api.fetchApi("/byokey/apigo/assets/" + action, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        cache: "no-store",
        signal,
    });
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) throw new Error(data?.error || "Unable to access the local ApiGo asset service.");
    return data;
}

function browse(node, environment, asset) {
    const { dialog, status } = panel("Workspace assets", environment.value);
    const form = element("form");
    const search = element("input", "", { type: "search", placeholder: "Search by name", maxLength: 255 });
    search.setAttribute("aria-label", "Asset name");
    const type = element("select");
    type.setAttribute("aria-label", "Media type");
    type.append(new Option("All types", ""), new Option("Images", "image"), new Option("Videos", "video"));
    form.append(search, type, element("button", "Search", { type: "submit" }));
    const list = element("div", "", { className: "asset-list" });
    const footer = element("footer");
    dialog.insertBefore(form, status);
    dialog.append(list, footer);
    const selectedEnvironment = environment.value;
    let pending;

    function choose(id) {
        if (environment.value !== selectedEnvironment) return dialog.close();
        node.graph?.beforeChange();
        asset.value = id;
        asset.callback?.(id);
        node.graph?.afterChange();
        node.setDirtyCanvas(true, true);
        dialog.close();
    }

    async function load(page, q = search.value.trim(), media_type = type.value) {
        pending?.abort();
        pending = new AbortController();
        const { signal } = pending;
        list.replaceChildren();
        footer.replaceChildren();
        status.textContent = "Loading assets…";
        try {
            const data = await request("list", { environment: selectedEnvironment, page, q, media_type }, signal);
            if (signal.aborted || !dialog.open) return;
            if (environment.value !== selectedEnvironment) return dialog.close();
            status.textContent = data.items.length ? "Select an asset to use its ID." : "No ready assets on this page.";
            for (const item of data.items) {
                const row = button("", () => choose(item.id));
                row.append(element("span", item.name), element("small", item.media_type), element("code", item.id));
                list.append(row);
            }
            const pages = Math.max(1, Math.ceil(data.total / data.page_size));
            const prev = button("Previous", () => load(page - 1, q, media_type));
            const next = button("Next", () => load(page + 1, q, media_type));
            prev.disabled = page <= 1;
            next.disabled = page >= pages;
            footer.append(prev, element("span", "Page " + page + " of " + pages), next);
            list.scrollTop = 0;
        } catch (error) {
            if (!signal.aborted) status.textContent = error.message;
        }
    }

    form.onsubmit = (event) => {
        event.preventDefault();
        load(1);
    };
    type.onchange = () => load(1);
    dialog.onclose = () => pending?.abort();
    dialog.showModal();
    search.focus();
    load(1);
}

async function download(environment, asset) {
    const body = { environment: environment.value, asset_id: asset.value };
    const { dialog, status } = panel("Temporary download link", body.environment);
    const pending = new AbortController();
    dialog.onclose = () => pending.abort();
    dialog.showModal();
    if (!body.asset_id?.trim()) {
        status.textContent = "Browse assets or enter a wma_ ID first.";
        return;
    }
    status.textContent = "Requesting a link…";
    try {
        const link = await request("download-link", body, pending.signal);
        if (!dialog.open || environment.value !== body.environment || asset.value !== body.asset_id) return dialog.close();
        status.textContent = body.asset_id + " · Expires " + new Date(link.expires_at).toLocaleString();
        const copy = button("Copy link", async () => {
            try {
                await navigator.clipboard.writeText(link.url);
                copy.textContent = "Copied";
            } catch {
                status.textContent = "Clipboard access denied. Right-click Open link to copy its address.";
            }
        });
        const open = element("a", "Open link", { href: link.url, target: "_blank", rel: "noopener noreferrer" });
        const actions = element("footer");
        actions.append(copy, open);
        dialog.append(element("p", "Anyone with this link can read the file. Opening it may incur transfer charges."), actions);
    } catch (error) {
        if (dialog.open) status.textContent = error.message;
    }
}

app.registerExtension({
    name: "BYOKey.ApiGo.Assets",
    nodeCreated(node) {
        if (node.comfyClass !== "BYOKey_ApiGo_AssetLink") return;
        if (!document.querySelector("link[data-byokey-assets]")) {
            const css = element("link", "", { rel: "stylesheet", href: new URL("./apigo_assets.css", import.meta.url).href });
            css.dataset.byokeyAssets = "";
            document.head.append(css);
        }
        const environment = node.widgets.find(w => w.name === "environment");
        const asset = node.widgets.find(w => w.name === "asset_id");
        for (const [label, action] of [
            ["Browse assets", () => browse(node, environment, asset)],
            ["Get download link", () => download(environment, asset)],
        ]) {
            const onClick = () => {
                const linked = node.inputs.find(input => input.link != null && ["environment", "asset_id"].includes(input.name));
                if (!linked) return action();
                const { dialog, status } = panel(label, "");
                status.textContent = "Disconnect " + linked.name + " to use this button. Running the workflow uses linked inputs.";
                dialog.showModal();
            };
            const widget = node.addWidget("button", label, null, onClick, { serialize: false });
            widget.serialize = false;
        }
        const [width, height] = node.computeSize();
        node.setSize([Math.max(width, 300), height]);
    },
});
