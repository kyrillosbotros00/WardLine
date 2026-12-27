const places = JSON.parse(document.querySelector('#places').textContent);
const form = document.querySelector('form');
const { customer, branch } = form.elements;
const submit = form.querySelector('button');
const pick = document.querySelector('.pick');

// A removed choice stays visible on a refused form until the person replaces it.
function choices(field, names) {
  // Only a fresh list can default to its first entry.
  const selected = field.dataset.choice ?? names[0];
  delete field.dataset.choice;
  const options = names.map(value => ({ value, selected: value === selected, disabled: false }));
  if (selected && !names.includes(selected)) {
    options.unshift({ value: selected, selected: true, disabled: true });
  }
  return options;
}

function fill(select, names) {
  const options = choices(select, names).map(({ value, selected, disabled }) =>
    Object.assign(new Option(value, value, false, selected), { disabled })
  );
  const selected = options.findIndex(option => option.selected);
  select.replaceChildren(...options);
  select.selectedIndex = selected;
}

function checkSelection() {
  submit.disabled = !customer.value || !branch.value || !pick.querySelector('input:enabled:checked');
}

function products() {
  const installed = places[customer.value]?.[branch.value];
  const names = Array.isArray(installed) ? installed : [];
  pick.querySelectorAll('label').forEach(label => label.remove());
  for (const { value, selected, disabled } of choices(pick, names)) {
    const label = document.createElement('label');
    const radio = Object.assign(document.createElement('input'), {
      type: 'radio', name: 'product', value, checked: selected, disabled
    });
    label.append(radio, ' ' + value);
    pick.append(label);
  }
  checkSelection();
}

function branches() {
  fill(branch, Object.keys(places[customer.value] ?? {}));
  products();
}

fill(customer, Object.keys(places));
branches();
customer.onchange = branches;
branch.onchange = products;
pick.onchange = checkSelection;
form.onsubmit = event => {
  if (submit.disabled) event.preventDefault();
};
