// Small helpers for the page: menu, soft animations on scroll, and the ticket flow.

const toggle = document.getElementById('nav-toggle');
const nav = document.getElementById('nav');
toggle.addEventListener('click', () => {
  const open = nav.classList.toggle('open');
  toggle.setAttribute('aria-expanded', String(open));
});
nav.querySelectorAll('a').forEach((link) => link.addEventListener('click', () => {
  nav.classList.remove('open');
  toggle.setAttribute('aria-expanded', 'false');
}));

// Show things softly when they come into view.
const revealObserver = new IntersectionObserver((entries) => {
  entries.forEach((entry) => {
    if (entry.isIntersecting) {
      entry.target.classList.add('in');
      revealObserver.unobserve(entry.target);
    }
  });
}, { threshold: 0.15 });

document.querySelectorAll('[data-reveal]').forEach((element) => {
  const parent = element.parentElement;
  const siblings = parent ? Array.from(parent.querySelectorAll(':scope > [data-reveal]')) : [];
  const index = siblings.indexOf(element);
  if (index > 0) element.style.setProperty('--i', String(Math.min(index, 6)));
  revealObserver.observe(element);
});

// Light up the ticket steps one by one when the flow is visible.
const flow = document.getElementById('flow');
if (flow) {
  const chips = Array.from(flow.querySelectorAll('.flow-step'));
  const flowObserver = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      chips.forEach((chip, index) => setTimeout(() => chip.classList.add('lit'), 300 + index * 320));
      flowObserver.unobserve(entry.target);
    });
  }, { threshold: 0.4 });
  flowObserver.observe(flow);
}

document.getElementById('year').textContent = new Date().getFullYear();
