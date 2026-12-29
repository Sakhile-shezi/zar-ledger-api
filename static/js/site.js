// Show that a form is being sent, and stop it being sent twice.
for (const form of document.querySelectorAll("form[data-busy]")) {
  const buttons = [...form.querySelectorAll("button")];
  let pressed;
  let label;
  form.addEventListener("submit", (event) => {
    if (event.defaultPrevented) return;
    pressed = event.submitter ?? buttons[0];
    label = pressed.textContent;
    for (const button of buttons) button.disabled = true;
    pressed.textContent = form.dataset.busy;
  });
  // Browsers restore the page as it was when someone goes back to it.
  window.addEventListener("pageshow", () => {
    for (const button of buttons) button.disabled = false;
    if (pressed) pressed.textContent = label;
  });
}

// Email users: find people, show how many will get it, and ask before sending.
const emailForm = document.querySelector(".email-users");
if (emailForm) {
  const send = emailForm.querySelector("[data-send]");
  const search = emailForm.querySelector("#find-person");
  const people = [...emailForm.querySelectorAll(".people-list label")];
  const chosen = () =>
    emailForm.elements.audience.value === "everyone"
      ? Number(emailForm.querySelector("[data-everyone]").dataset.everyone)
      : people.filter((label) => label.querySelector("input").checked).length;
  const describe = () => `${chosen()} ${chosen() === 1 ? "person" : "people"}`;
  const update = () => {
    send.textContent = `Send to ${describe()}`;
  };

  emailForm.addEventListener("change", update);
  window.addEventListener("pageshow", update);
  search.addEventListener("input", () => {
    const wanted = search.value.trim().toLowerCase();
    for (const label of people) label.hidden = !label.textContent.toLowerCase().includes(wanted);
  });
  // Enter in the search box shouldn't send the email.
  search.addEventListener("keydown", (event) => {
    if (event.key === "Enter") event.preventDefault();
  });
  send.addEventListener("click", (event) => {
    if (chosen() && !confirm(`Send this email to ${describe()}? You can't undo this.`)) {
      event.preventDefault();
    }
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
document.querySelector(".has-error :is(input, select, textarea)")?.focus();
