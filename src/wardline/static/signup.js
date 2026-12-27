const places = JSON.parse(document.querySelector('#places').textContent);
const { customer, branch } = document.querySelector('form').elements;
const pick = document.querySelector('.pick');

// A removed choice stays visible on a refused form until the person replaces it.
function choices(field, names) {
  const selected = field.dataset.choice || names[0];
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
  select.replaceChildren(...options);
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
}

function branches() {
  fill(branch, Object.keys(places[customer.value] ?? {}));
  products();
}

fill(customer, Object.keys(places));
branches();
customer.onchange = branches;
branch.onchange = products;
