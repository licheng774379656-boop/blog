const headerSearch = document.querySelector("[data-header-search]");

document.addEventListener("keydown", (event) => {
  const isTyping = event.target instanceof Element &&
    event.target.closest("input, textarea, select, [contenteditable]");
  if (event.key === "/" && !isTyping && !event.metaKey && !event.ctrlKey && !event.altKey &&
      !document.querySelector("dialog[open]") && headerSearch) {
    event.preventDefault();
    headerSearch.focus();
  }
});

document.querySelectorAll("[data-copy-link]").forEach((button) => {
  button.addEventListener("click", async () => {
    const link = button.dataset.copyLink || window.location.href.split("#")[0];
    try {
      await navigator.clipboard.writeText(link);
      button.querySelector("span").textContent = "已复制";
    } catch {
      window.prompt("复制链接", link);
    }
  });
});

const mediaDialog = document.querySelector("[data-media-dialog]");

if (mediaDialog) {
  const bodyInput = document.querySelector("[data-body]");
  const coverInput = document.querySelector("[data-cover]");
  const coverPreview = document.querySelector("[data-cover-preview]");
  const items = mediaDialog.querySelector("[data-media-items]");
  const feedback = mediaDialog.querySelector("[data-media-feedback]");
  const more = mediaDialog.querySelector("[data-media-more]");
  const upload = mediaDialog.querySelector("[data-dialog-upload]");
  let target = "cover";
  let page = 1;

  function selectImage(file) {
    if (target === "cover") {
      coverInput.value = file.filename;
      coverPreview.src = file.url;
      coverPreview.hidden = false;
    } else {
      bodyInput.setRangeText(`\n![图片](${file.url})\n`, bodyInput.selectionStart, bodyInput.selectionEnd, "end");
    }
    mediaDialog.close();
    if (target === "body") bodyInput.focus();
  }

  function imageChoice(file) {
    const button = document.createElement("button");
    const image = document.createElement("img");
    const name = document.createElement("span");
    button.type = "button";
    button.className = "media-choice";
    image.src = file.url;
    image.alt = "";
    image.loading = "lazy";
    name.className = "media-name";
    name.textContent = file.original_name;
    button.append(image, name);
    button.addEventListener("click", () => selectImage(file));
    return button;
  }

  async function loadImages(reset) {
    if (reset) {
      page = 1;
      items.replaceChildren();
      more.hidden = true;
    }
    const url = new URL(mediaDialog.dataset.libraryUrl, window.location.origin);
    url.search = new URLSearchParams({ format: "json", page });
    feedback.textContent = "正在读取图片…";
    more.disabled = true;
    try {
      const result = await fetch(url, { headers: { Accept: "application/json" } });
      if (!result.ok) throw new Error();
      const { files, more: hasMore } = await result.json();
      items.append(...files.map(imageChoice));
      more.hidden = !hasMore;
      feedback.textContent = items.children.length ? "" : "图片库为空，可先上传一张图片。";
      page += 1;
    } catch {
      feedback.textContent = "读取失败，请重新打开图片库重试。";
    } finally {
      more.disabled = false;
    }
  }

  document.querySelectorAll("[data-open-media]").forEach((button) => {
    button.addEventListener("click", () => {
      target = button.dataset.openMedia;
      mediaDialog.showModal();
      loadImages(true);
    });
  });
  more.addEventListener("click", () => loadImages(false));
  upload.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = upload.querySelector("button");
    button.disabled = true;
    feedback.textContent = "正在上传…";
    try {
      const result = await fetch(mediaDialog.dataset.libraryUrl, {
        method: "POST",
        body: new FormData(upload),
        headers: { "X-CSRF-Token": mediaDialog.dataset.csrf, Accept: "application/json" },
      });
      const payload = await result.json();
      if (!result.ok) {
        feedback.textContent = payload.error || "上传失败，请重试。";
        return;
      }
      upload.reset();
      selectImage(payload);
    } catch {
      feedback.textContent = "上传失败，请检查图片大小或重新登录。";
    } finally {
      button.disabled = false;
    }
  });
  coverInput.addEventListener("input", () => {
    if (!coverInput.value.trim()) coverPreview.hidden = true;
  });
}
