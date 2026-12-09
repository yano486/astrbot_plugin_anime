// Run this same DOM audit in an existing browser or a Playwright test frame.
function auditManagementLayout() {
  const failures = [];
  const check = (condition, message) => { if (!condition) failures.push(message); };
  const visible = node => Boolean(node?.getClientRects().length);
  const rect = node => node.getBoundingClientRect();
  const view = document.body.dataset.view;
  check(document.documentElement.scrollWidth <= innerWidth, `${view}: horizontal document overflow`);
  check(getComputedStyle(document.querySelector('.view-tabs')).display === 'flex', 'navigation must be horizontal');
  if (view === 'catalog') {
    const card = document.querySelector('.anime-card');
    const browser = rect(document.querySelector('.r5-browser'));
    const side = rect(document.querySelector('.r5-session-side'));
    check(innerWidth > 760 ? side.x >= browser.right : side.bottom <= browser.y, 'session placement differs from the accepted layout');
    const extra = document.querySelector('.r5-extra-filters');
    check(Boolean(extra) && ['region', 'adaptation-type', 'source'].every(id => extra.contains(document.getElementById(id))), 'advanced filters must be grouped');
    if (card) {
      const cover = rect(card.querySelector('.cover'));
      const main = rect(card.querySelector('.card-main'));
      check(cover.width >= rect(card).width - 20, 'cover must fill the vertical card');
      check(Math.abs(cover.width / cover.height - 0.75) < 0.01, 'cover must retain the accepted 3:4 proportion');
      check(main.y >= cover.bottom - 1, 'card copy must sit below the cover');
      check(Boolean(card.querySelector('.r5-card-options-body .original')), 'metadata must remain in reminder details');
      check(Boolean(card.querySelector('.r5-subscribe .card-check')), 'subscription action must remain on the cover');
    }
  } else if (view === 'settings') {
    check(document.querySelectorAll('.r5-settings-tab').length === 5, 'all five settings categories must remain available');
    check(visible(document.querySelector('.r5-settings-heading #save-preferences')), 'settings save must remain available in every category');
    check([...document.querySelector('.r5-settings-body').children].filter(visible).length === 1, 'settings must display one category at a time');
  } else if (view === 'messages') {
    const cards = [...document.querySelectorAll('.message-template-card')];
    const active = cards.filter(visible);
    check(active.length === 1 && active[0].open, 'one open template editor must be visible');
    check(document.querySelectorAll('.r5-template-item').length === cards.length, 'every template must remain selectable');
    check(document.querySelectorAll('#message-templates textarea').length === cards.length, 'inactive template values must remain in the document');
    check(document.querySelector('.r5-variables-aside .template-variables')?.querySelector('.variable-chip')?.dataset.templateKey === active[0]?.dataset.glassKey || !document.querySelector('.r5-variables-aside .variable-chip'), 'variable actions must target the current editor');
    check(visible(document.querySelector('.r5-message-heading #save-message-templates')), 'message save must remain available');
  }
  for (const popup of document.querySelectorAll('.select-popover, .date-popover, .r5-extra-grid, .r5-source-details .source-status')) {
    if (!visible(popup)) continue;
    const box = rect(popup);
    check(box.left >= 0 && box.right <= innerWidth + 1, `${popup.className}: popup must stay within the viewport`);
    const x = box.x + box.width / 2, y = box.y + box.height / 2;
    if (y >= 0 && y < innerHeight) check(popup.contains(document.elementFromPoint(x, y)), `${popup.className}: popup must receive pointer input above cards`);
  }
  return { view, width: innerWidth, failures };
}

module.exports = auditManagementLayout;
