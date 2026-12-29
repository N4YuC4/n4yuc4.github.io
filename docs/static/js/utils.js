// utils.js - Shared interactive utilities (zero external dependencies)

const CODE_I18N = {
    en: {
        defaultLang: 'CODE',
        copy: 'Copy',
        copied: 'Copied',
        failed: 'Copy failed',
        ariaCopy: 'Copy code'
    },
    tr: {
        defaultLang: 'KOD',
        copy: 'Kopyala',
        copied: 'Kopyalandı',
        failed: 'Kopyalanamadı',
        ariaCopy: 'Kodu kopyala'
    }
};

const SVG_CODE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="16 18 22 12 16 6"></polyline><polyline points="8 6 2 12 8 18"></polyline></svg>';
const SVG_COPY = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>';
const SVG_CHECK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"></polyline></svg>';

/**
 * Returns the localized label bundle based on <html lang>.
 */
function getCodeLabels() {
    const lang = (document.documentElement.lang || 'en').toLowerCase().slice(0, 2);
    return CODE_I18N[lang] || CODE_I18N.en;
}

/**
 * Copies text to clipboard using Clipboard API in secure contexts with execCommand fallback
 * for non-HTTPS LAN origins (e.g., http://192.168.x.x).
 */
async function copyTextToClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return;
    }

    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'fixed';
    textarea.style.top = '0';
    textarea.style.left = '-9999px';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);

    try {
        textarea.select();
        textarea.setSelectionRange(0, text.length);
        const copied = document.execCommand('copy');
        if (!copied) {
            throw new Error('execCommand copy returned false');
        }
    } finally {
        document.body.removeChild(textarea);
    }
}

/**
 * Initializes persistent dark/light theme toggling with system preference sync.
 */
export function initThemeToggle() {
    const buttons = document.querySelectorAll('[data-theme-toggle]');
    if (!buttons.length) return;

    const syncButtons = (theme) => {
        const isLight = theme === 'light';
        buttons.forEach((btn) => {
            btn.setAttribute('aria-pressed', String(isLight));
        });
    };

    const currentTheme = document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';
    syncButtons(currentTheme);

    buttons.forEach((btn) => {
        btn.addEventListener('click', () => {
            const nextTheme = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
            document.documentElement.dataset.theme = nextTheme;
            try {
                localStorage.setItem('theme', nextTheme);
            } catch (_) {
                // Storage may be disabled in private browsing
            }
            syncButtons(nextTheme);
        });
    });

    if (window.matchMedia) {
        const mq = window.matchMedia('(prefers-color-scheme: light)');
        const handleSystemChange = (event) => {
            let stored = null;
            try {
                stored = localStorage.getItem('theme');
            } catch (_) {
                stored = null;
            }
            if (stored !== 'light' && stored !== 'dark') {
                const systemTheme = event.matches ? 'light' : 'dark';
                document.documentElement.dataset.theme = systemTheme;
                syncButtons(systemTheme);
            }
        };
        if (mq.addEventListener) {
            mq.addEventListener('change', handleSystemChange);
        }
    }
}

/**
 * Initializes accessible mobile navigation using native Popover API with fallback.
 */
export function initMobileMenu(hamburgerButton, mobileMenuOverlay, closeButton, mobileNavLinks) {
    if (!hamburgerButton || !mobileMenuOverlay) return;

    const supportsPopover = typeof mobileMenuOverlay.showPopover === 'function';

    const syncState = (isOpen) => {
        hamburgerButton.setAttribute('aria-expanded', String(isOpen));
        document.body.classList.toggle('no-scroll', isOpen);
    };

    const closeFallback = () => {
        mobileMenuOverlay.classList.remove('open');
        syncState(false);
    };

    const closeMenu = () => {
        if (supportsPopover) {
            try {
                if (mobileMenuOverlay.matches(':popover-open')) {
                    mobileMenuOverlay.hidePopover();
                }
            } catch (_) {
                closeFallback();
            }
        } else {
            closeFallback();
        }
    };

    if (supportsPopover) {
        mobileMenuOverlay.addEventListener('toggle', (event) => {
            const isOpen = event.newState === 'open';
            syncState(isOpen);
        });
    } else {
        mobileMenuOverlay.removeAttribute('popover');
        hamburgerButton.addEventListener('click', () => {
            mobileMenuOverlay.classList.add('open');
            syncState(true);
        });
        if (closeButton) {
            closeButton.addEventListener('click', closeFallback);
        }
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && mobileMenuOverlay.classList.contains('open')) {
                closeFallback();
                hamburgerButton.focus();
            }
        });
    }

    mobileNavLinks.forEach((link) => {
        link.addEventListener('click', closeMenu);
    });

    if (window.matchMedia) {
        const desktopMq = window.matchMedia('(min-width: 1024px)');
        const onResize = (event) => {
            if (event.matches) {
                closeMenu();
            }
        };
        if (desktopMq.addEventListener) {
            desktopMq.addEventListener('change', onResize);
        }
    }
}

/**
 * Toggles scrolled header styling via IntersectionObserver (zero scroll listeners).
 */
export function initHeaderScroll(mainHeader, sentinel) {
    if (!mainHeader || !sentinel || typeof IntersectionObserver === 'undefined') return;

    const observer = new IntersectionObserver(
        (entries) => {
            const entry = entries[0];
            mainHeader.classList.toggle('is-scrolled', !entry.isIntersecting);
        },
        { threshold: 0 }
    );

    observer.observe(sentinel);
}

/**
 * Initializes accessible portfolio tag filtering with live region count updates.
 */
export function initPortfolioFilter() {
    const filterBar = document.getElementById('portfolio-filter-bar');
    if (!filterBar) return;

    const grid = document.getElementById('portfolio-grid');
    const buttons = filterBar.querySelectorAll('.filter-btn');
    const cards = document.querySelectorAll('#portfolio-grid .project-card');
    const emptyState = document.getElementById('portfolio-empty-state');
    const clearBtn = document.getElementById('portfolio-clear-filter-btn');
    const statusEl = document.getElementById('portfolio-status');

    const prefersReducedMotion =
        window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    const announceCount = (count) => {
        if (!statusEl) return;
        const template = statusEl.getAttribute('data-template') || '{count} projects shown';
        statusEl.textContent = template.replace('{count}', String(count));
    };

    const applyFilter = (rawTag) => {
        const tag = rawTag || 'all';
        const tagLower = tag.toLowerCase();
        let visibleCount = 0;

        buttons.forEach((btn) => {
            const btnTag = (btn.getAttribute('data-tag') || '').toLowerCase();
            const isActive = btnTag === tagLower;
            btn.classList.toggle('active', isActive);
            btn.setAttribute('aria-pressed', String(isActive));
        });

        if (grid) {
            grid.classList.toggle('is-filtered', tagLower !== 'all');
        }

        cards.forEach((card) => {
            const cardTags = (card.getAttribute('data-tags') || '')
                .split(',')
                .map((t) => t.trim().toLowerCase())
                .filter(Boolean);

            const matches = tagLower === 'all' || cardTags.includes(tagLower);

            if (matches) {
                card.hidden = false;
                card.classList.remove('is-hiding');
                visibleCount++;
            } else if (prefersReducedMotion) {
                card.hidden = true;
                card.classList.remove('is-hiding');
            } else {
                card.classList.add('is-hiding');
                window.setTimeout(() => {
                    if (card.classList.contains('is-hiding')) {
                        card.hidden = true;
                    }
                }, 180);
            }
        });

        if (emptyState) {
            emptyState.hidden = visibleCount !== 0;
        }

        announceCount(visibleCount);

        if (window.history && typeof window.history.replaceState === 'function') {
            const url = new URL(window.location.href);
            if (tagLower === 'all') {
                url.searchParams.delete('tag');
            } else {
                url.searchParams.set('tag', tag);
            }
            const nextUrl = url.pathname + url.search + url.hash;
            window.history.replaceState(null, '', nextUrl);
        }
    };

    buttons.forEach((btn) => {
        btn.addEventListener('click', () => {
            const selectedTag = btn.getAttribute('data-tag') || 'all';
            applyFilter(selectedTag);
        });
    });

    if (clearBtn) {
        clearBtn.addEventListener('click', () => {
            applyFilter('all');
            const allBtn = filterBar.querySelector('[data-tag="all"]');
            if (allBtn) allBtn.focus();
        });
    }

    const urlParams = new URLSearchParams(window.location.search);
    const tagFromUrl = urlParams.get('tag');
    if (tagFromUrl) {
        applyFilter(tagFromUrl);
    }
}

/**
 * Wraps build-time Pygments code blocks with a language header and localized copy button.
 */
export function setupCodeBlocks() {
    const labels = getCodeLabels();
    const targets = document.querySelectorAll('.prose .codehilite, .prose > pre');

    targets.forEach((target) => {
        if (target.closest('.code-wrapper')) return;

        const pre = target.tagName === 'PRE' ? target : target.querySelector('pre');
        const codeEl = pre ? pre.querySelector('code') || pre : null;
        if (!pre || !codeEl) return;

        let language = (target.getAttribute('data-lang') || '').trim().toUpperCase();
        if (!language) {
            codeEl.classList.forEach((cls) => {
                if (cls.startsWith('language-')) {
                    language = cls.replace('language-', '').toUpperCase();
                }
            });
        }
        if (!language) {
            language = labels.defaultLang;
        }

        const wrapper = document.createElement('div');
        wrapper.className = 'code-wrapper';

        const header = document.createElement('div');
        header.className = 'code-header';

        const langBadge = document.createElement('div');
        langBadge.className = 'language-label';
        langBadge.innerHTML = SVG_CODE;
        const langText = document.createElement('span');
        langText.textContent = language;
        langBadge.appendChild(langText);

        const copyBtn = document.createElement('button');
        copyBtn.type = 'button';
        copyBtn.className = 'copy-btn';
        copyBtn.setAttribute('aria-label', labels.ariaCopy);
        copyBtn.innerHTML = SVG_COPY;
        const copyText = document.createElement('span');
        copyText.textContent = labels.copy;
        copyBtn.appendChild(copyText);

        let resetTimer = null;
        copyBtn.addEventListener('click', async () => {
            if (resetTimer) window.clearTimeout(resetTimer);
            const rawText = codeEl.textContent || '';
            try {
                await copyTextToClipboard(rawText);
                copyBtn.classList.remove('is-error');
                copyBtn.classList.add('is-copied');
                copyBtn.innerHTML = SVG_CHECK;
                copyText.textContent = labels.copied;
                copyBtn.appendChild(copyText);
            } catch (_) {
                copyBtn.classList.remove('is-copied');
                copyBtn.classList.add('is-error');
                copyText.textContent = labels.failed;
            }
            resetTimer = window.setTimeout(() => {
                copyBtn.classList.remove('is-copied', 'is-error');
                copyBtn.innerHTML = SVG_COPY;
                copyText.textContent = labels.copy;
                copyBtn.appendChild(copyText);
            }, 2000);
        });

        header.appendChild(langBadge);
        header.appendChild(copyBtn);

        target.parentNode.insertBefore(wrapper, target);
        wrapper.appendChild(header);
        wrapper.appendChild(target);
    });
}

/**
 * Enables one-click email copying with inline status announcements.
 */
export function initEmailCopy() {
    const buttons = document.querySelectorAll('[data-copy-email]');
    if (!buttons.length) return;

    buttons.forEach((btn) => {
        const container = btn.closest('.contact-copy-row');
        const statusEl = container ? container.querySelector('[data-copy-status]') : null;
        const labelSpan = btn.querySelector('span');
        const defaultLabel = btn.getAttribute('data-label-default') || 'Copy Email';
        const copiedLabel = btn.getAttribute('data-label-copied') || 'Copied';
        const errorLabel = btn.getAttribute('data-label-error') || 'Copy failed';
        let resetTimer = null;

        btn.addEventListener('click', async () => {
            if (resetTimer) window.clearTimeout(resetTimer);
            const email = btn.getAttribute('data-copy-email') || '';
            const setIcon = (svgMarkup) => {
                const existingSvg = btn.querySelector('svg');
                if (!existingSvg) return;
                const template = document.createElement('template');
                template.innerHTML = svgMarkup;
                const nextSvg = template.content.firstElementChild;
                if (nextSvg) {
                    nextSvg.classList.add('btn-icon');
                    existingSvg.replaceWith(nextSvg);
                }
            };
            try {
                await copyTextToClipboard(email);
                btn.classList.remove('is-error');
                btn.classList.add('is-copied');
                setIcon(SVG_CHECK);
                if (labelSpan) labelSpan.textContent = copiedLabel;
                if (statusEl) {
                    statusEl.classList.remove('is-error');
                    statusEl.textContent = copiedLabel;
                }
            } catch (_) {
                btn.classList.remove('is-copied');
                btn.classList.add('is-error');
                if (labelSpan) labelSpan.textContent = errorLabel;
                if (statusEl) {
                    statusEl.classList.add('is-error');
                    statusEl.textContent = errorLabel;
                }
            }
            resetTimer = window.setTimeout(() => {
                btn.classList.remove('is-copied', 'is-error');
                setIcon(SVG_COPY);
                if (labelSpan) labelSpan.textContent = defaultLabel;
                if (statusEl) {
                    statusEl.classList.remove('is-error');
                    statusEl.textContent = '';
                }
            }, 2200);
        });
    });
}

/**
 * Highlights the active Table of Contents heading via IntersectionObserver.
 */
export function initTocSpy() {
    const desktopTocLinks = Array.from(document.querySelectorAll('.case-toc .toc-link'));
    const mobileToc = document.querySelector('.case-toc-mobile');

    if (mobileToc) {
        mobileToc.querySelectorAll('.toc-link').forEach((link) => {
            link.addEventListener('click', () => {
                mobileToc.removeAttribute('open');
            });
        });
    }

    if (!desktopTocLinks.length || typeof IntersectionObserver === 'undefined') return;

    const headingMap = new Map();
    const headings = [];
    desktopTocLinks.forEach((link) => {
        const href = link.getAttribute('href') || '';
        if (!href.startsWith('#')) return;
        const id = decodeURIComponent(href.slice(1));
        const heading = document.getElementById(id);
        if (heading) {
            headingMap.set(id, link);
            headings.push(heading);
        }
    });

    if (!headings.length) return;

    const setActive = (id) => {
        desktopTocLinks.forEach((link) => {
            const href = link.getAttribute('href') || '';
            const isActive = decodeURIComponent(href.slice(1)) === id;
            link.classList.toggle('is-active', isActive);
            if (isActive) {
                link.setAttribute('aria-current', 'location');
            } else {
                link.removeAttribute('aria-current');
            }
        });
    };

    setActive(headings[0].id);

    const observer = new IntersectionObserver(
        (entries) => {
            const visible = entries
                .filter((entry) => entry.isIntersecting)
                .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
            if (visible.length) {
                setActive(visible[0].target.id);
            }
        },
        { rootMargin: '-88px 0px -65% 0px', threshold: 0 }
    );

    headings.forEach((h) => observer.observe(h));
}

/**
 * Highlights the active navigation link and sets aria-current="page".
 */
export function highlightActiveLink() {
    const path = window.location.pathname;

    let normalizedPath = path;
    if (path.startsWith('/tr/')) {
        normalizedPath = path.substring(3);
    } else if (path === '/tr') {
        normalizedPath = '/';
    }

    const navMap = {
        '/index.html': 'home',
        '/': 'home',
        '/blog.html': 'blog',
        '/portfolio.html': 'portfolio',
        '/publications.html': 'publications',
        '/about.html': 'about',
        '/contact.html': 'contact'
    };

    let activeKey = navMap[normalizedPath];
    if (!activeKey && normalizedPath.includes('/portfolio/')) {
        activeKey = 'portfolio';
    }

    if (activeKey) {
        const desktopLink = document.getElementById(`nav-${activeKey}`);
        if (desktopLink) {
            desktopLink.classList.add('active');
            desktopLink.setAttribute('aria-current', 'page');
        }

        const mobileLink = document.getElementById(`mobile-nav-${activeKey}`);
        if (mobileLink) {
            mobileLink.classList.add('active');
            mobileLink.setAttribute('aria-current', 'page');
        }
    }
}
