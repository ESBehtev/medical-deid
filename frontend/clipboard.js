export default function ({ parentElement, setTriggerValue, data }) {
  const field = parentElement.querySelector("textarea");
  const status = parentElement.querySelector("[role=status]");

  let generation = 0;
  function onPaste(event) {
    const ticket = ++generation;
    function reject(message) {
      if (ticket !== generation) return;
      status.textContent = message;
      field.value = "";
      setTriggerValue("paste", {error: true});
    }
    const clipboard = event.clipboardData;
    event.preventDefault();
    if (!clipboard) return reject("Нет доступа к буферу обмена.");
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
    if (image) {
      if (image.size > data.maxBytes) {
        reject("Изображение больше 10 МиБ.");
        return;
      }
      const current = new FileReader();
      current.onload = () => {
        if (ticket !== generation) return;
        setTriggerValue("paste", {
          type: image.type,
          content: current.result.split(",", 2)[1]
        });
        status.textContent = "Изображение добавлено.";
        field.value = "";
      };
      current.onerror = current.onabort = () => reject("Не удалось прочитать изображение.");
      current.readAsDataURL(image);
      return;
    }
    const text = clipboard.getData("text/plain");
    if (!text.trim()) {
      reject("Скопируйте текст, PNG или JPEG.");
    } else if (new TextEncoder().encode(text).length > data.maxBytes) {
      reject("Текст слишком большой.");
    } else {
      setTriggerValue("paste", { type: "text/plain", content: text });
      status.textContent = "Текст добавлен.";
      field.value = "";
    }
  }
  field.addEventListener("paste", onPaste);
  return () => {
    generation++;
    field.removeEventListener("paste", onPaste);
  };
}
