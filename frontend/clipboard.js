export default function ({ parentElement, setTriggerValue, data }) {
  const field = parentElement.querySelector("textarea");
  const status = parentElement.querySelector("[role=status]");

  function onPaste(event) {
    const clipboard = event.clipboardData;
    if (!clipboard) return;
    const files = Array.from(clipboard.files);
    if (!files.length) {
      for (const item of clipboard.items) {
        const file = item.kind === "file" && item.getAsFile();
        if (file) files.push(file);
      }
    }
    const image = files.find(file =>
      ["image/png", "image/jpeg"].includes(file.type)
    );
    event.preventDefault();
    if (image) {
      if (image.size > data.maxBytes) {
        status.textContent = "Изображение больше 10 МиБ.";
        return;
      }
      const current = new FileReader();
      current.onload = () => {
        setTriggerValue("paste", {
          type: image.type,
          content: current.result.split(",", 2)[1]
        });
        status.textContent = "Изображение добавлено.";
        field.value = "";
      };
      current.onerror = () => { status.textContent = "Не удалось прочитать изображение."; };
      current.readAsDataURL(image);
      return;
    }
    const text = clipboard.getData("text/plain");
    if (!text.trim()) {
      status.textContent = "Скопируйте текст, PNG или JPEG.";
    } else if (new TextEncoder().encode(text).length > data.maxBytes) {
      status.textContent = "Текст слишком большой.";
    } else {
      setTriggerValue("paste", { type: "text/plain", content: text });
      status.textContent = "Текст добавлен.";
      field.value = "";
    }
  }
  field.addEventListener("paste", onPaste);
  return () => {
    field.removeEventListener("paste", onPaste);
  };
}
