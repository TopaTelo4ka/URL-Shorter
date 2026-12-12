const form = document.querySelector("form");
const result = document.querySelector("section");
const statusLine = document.querySelector("p");
const link = document.querySelector("#link");
form.onsubmit = async event => {
  event.preventDefault();
  form.querySelector("button").disabled = true;
  result.hidden = true;
  statusLine.textContent = "";
  try {
    const response = await fetch("/links", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({url: document.querySelector("#url").value})
    });
    if (!response.ok) throw Error("Проверьте адрес. Нужна ссылка HTTP или HTTPS без логина и пароля.");
    const {short, qr} = await response.json();
    link.href = link.textContent = short;
    document.querySelector("#save").href = document.querySelector("img").src =
      "data:image/svg+xml;base64," + qr;
    form.reset();
    result.hidden = false;
  } catch (error) {
    statusLine.textContent = error instanceof TypeError ? "Проверьте, запущен ли сервис." : error.message;
  } finally {
    form.querySelector("button").disabled = false;
  }
};
document.querySelector("#copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(link.href);
    statusLine.textContent = "Ссылка скопирована";
  } catch {
    statusLine.textContent = "Выделите ссылку и скопируйте вручную";
  }
};
