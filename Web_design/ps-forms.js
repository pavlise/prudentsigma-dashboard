(function() {
  // Single config block — paste a Formspree / Beehiiv / Substack / Cal.com URL when ready.
  const PS_FORM_CONFIG = {
    FORMSPREE_CONTACT_ENDPOINT: "",
    NEWSLETTER_ENDPOINT: "",
    BOOKING_URL: "",
    CONTACT_EMAIL: "pavlos@prudentsigma.com",
    RSS_FEED_URL: "reports/feed.xml"
  };

  function showNotice(targetEl, html) {
    if (!targetEl) return;
    targetEl.innerHTML = html;
    targetEl.classList.add('visible');
    targetEl.style.display = 'block';
  }

  function wireCopyButtons(container) {
    if (!container) return;
    container.querySelectorAll('[data-copy-email]').forEach(btn => {
      btn.addEventListener('click', () => {
        const email = btn.getAttribute('data-copy-email');
        if (navigator.clipboard && email) {
          navigator.clipboard.writeText(email).then(() => {
            const orig = btn.textContent;
            btn.textContent = 'Copied!';
            setTimeout(() => { btn.textContent = orig; }, 1800);
          });
        }
      });
    });
  }

  // Contact Form (#contact-form)
  const contactForm = document.getElementById('contact-form');
  const contactSuccess = document.getElementById('contact-success');
  if (contactForm) {
    contactForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const name = (document.getElementById('cf-name')?.value || '').trim();
      const email = (document.getElementById('cf-email')?.value || '').trim();
      const org = (document.getElementById('cf-org')?.value || '').trim();
      const type = (document.getElementById('cf-type')?.value || 'General Inquiry').trim();
      const msg = (document.getElementById('cf-message')?.value || '').trim();

      if (PS_FORM_CONFIG.FORMSPREE_CONTACT_ENDPOINT) {
        try {
          const resp = await fetch(PS_FORM_CONFIG.FORMSPREE_CONTACT_ENDPOINT, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
            body: JSON.stringify({ name, email, org, type, message: msg })
          });
          if (!resp.ok) throw new Error('HTTP ' + resp.status);
          contactForm.style.display = 'none';
          showNotice(contactSuccess, 'Inquiry sent. Expect a direct response within 1–2 business days.');
          return;
        } catch (err) {
          showNotice(contactSuccess, 'Form submission failed (' + err.message + '). Please email <a href="mailto:' + PS_FORM_CONFIG.CONTACT_EMAIL + '" style="color:var(--gold-warm);">' + PS_FORM_CONFIG.CONTACT_EMAIL + '</a> directly.');
          return;
        }
      }

      const subject = encodeURIComponent('[PrudentSigma] ' + type + ' — ' + (name || 'Website Inquiry'));
      const body = encodeURIComponent(
        'Name: ' + name + '\n' +
        'Email: ' + email + '\n' +
        (org ? 'Organisation: ' + org + '\n' : '') +
        'Enquiry Type: ' + type + '\n\n' + msg
      );
      const mailto = 'mailto:' + PS_FORM_CONFIG.CONTACT_EMAIL + '?subject=' + subject + '&body=' + body;
      window.location.href = mailto;
      showNotice(
        contactSuccess,
        'Your email client has been opened with a pre-filled inquiry to <strong style="color:var(--text-1);">' + PS_FORM_CONFIG.CONTACT_EMAIL + '</strong>. ' +
        'If your email app did not open, click <a href="' + mailto + '" style="color:var(--gold-warm);text-decoration:underline;">Open Email Draft</a> or ' +
        '<button type="button" data-copy-email="' + PS_FORM_CONFIG.CONTACT_EMAIL + '" class="btn btn-outline" style="padding:4px 10px;font-size:0.75rem;margin-left:6px;">Copy email address</button>.'
      );
      wireCopyButtons(contactSuccess);
    });
  }

  // Newsletter / Daily Brief Subscribe Forms (#newsletter-form, #main-signup-form)
  ['newsletter-form', 'main-signup-form'].forEach(formId => {
    const form = document.getElementById(formId);
    if (!form) return;
    const successEl = document.getElementById(formId === 'main-signup-form' ? 'main-signup-success' : 'newsletter-success');
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const emailInput = form.querySelector('input[type="email"]');
      const nameInput = form.querySelector('input[type="text"]');
      const subscriberEmail = (emailInput?.value || '').trim();
      const subscriberName = (nameInput?.value || '').trim();

      if (PS_FORM_CONFIG.NEWSLETTER_ENDPOINT) {
        try {
          const resp = await fetch(PS_FORM_CONFIG.NEWSLETTER_ENDPOINT, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
            body: JSON.stringify({ email: subscriberEmail, name: subscriberName })
          });
          if (!resp.ok) throw new Error('HTTP ' + resp.status);
          form.style.display = 'none';
          showNotice(successEl, 'Subscribed to the PrudentSigma Daily Brief.');
          return;
        } catch (err) {
          showNotice(successEl, 'Subscription request failed. You can subscribe immediately via <a href="' + PS_FORM_CONFIG.RSS_FEED_URL + '" style="color:var(--gold-warm);">RSS Feed</a>.');
          return;
        }
      }

      const subject = encodeURIComponent('Subscribe to PrudentSigma Daily Brief');
      const body = encodeURIComponent(
        'Please add me to the PrudentSigma Daily Brief email list.\n\n' +
        (subscriberName ? 'Name: ' + subscriberName + '\n' : '') +
        'Email: ' + subscriberEmail
      );
      const mailto = 'mailto:' + PS_FORM_CONFIG.CONTACT_EMAIL + '?subject=' + subject + '&body=' + body;
      window.location.href = mailto;
      showNotice(
        successEl,
        'Direct email sign-up opens a pre-filled request to <strong style="color:var(--text-1);">' + PS_FORM_CONFIG.CONTACT_EMAIL + '</strong>. ' +
        '<a href="' + mailto + '" style="color:var(--gold-warm);text-decoration:underline;">Open Subscribe Email</a> · ' +
        '<a href="' + PS_FORM_CONFIG.RSS_FEED_URL + '" style="color:#62B8AD;text-decoration:underline;">Subscribe via RSS (Instant)</a> · ' +
        '<button type="button" data-copy-email="' + PS_FORM_CONFIG.CONTACT_EMAIL + '" class="btn btn-outline" style="padding:3px 9px;font-size:0.72rem;margin-left:4px;">Copy email</button>'
      );
      wireCopyButtons(successEl);
    });
  });
})();
