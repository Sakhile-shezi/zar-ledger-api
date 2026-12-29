// Show that a form is being sent, and stop it being sent twice.
for (const form of document.querySelectorAll("form[data-busy]")) {
  const button = form.querySelector("button");
  const label = button.textContent;
  form.addEventListener("submit", () => {
    button.disabled = true;
    button.textContent = form.dataset.busy;
  });
  // Browsers restore the page as it was when someone goes back to it.
  window.addEventListener("pageshow", () => {
    button.disabled = false;
    button.textContent = label;
  });
}

for (const select of document.querySelectorAll("select[data-autosubmit]")) {
  select.addEventListener("change", () => select.form.submit());
}

// Date boxes can show 12/11 for 11 December or 12 November, so also say it in words.
for (const input of document.querySelectorAll("[data-spell-out]")) {
  const help = document.getElementById(`${input.id}_helptext`);
  const original = help.textContent;
  const style = { weekday: "long", day: "numeric", month: "long", year: "numeric" };
  const update = () => {
    help.textContent = input.value
      ? new Date(`${input.value}T00:00`).toLocaleDateString("en-ZA", style)
      : original;
  };
  input.addEventListener("input", update);
  window.addEventListener("pageshow", update);
}

// Go straight to the first thing that needs fixing.
document.querySelector(".has-error input, .has-error select")?.focus();
