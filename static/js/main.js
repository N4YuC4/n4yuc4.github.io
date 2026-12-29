// main.js - Application bootstrap and module initialization

import {
    initThemeToggle,
    initMobileMenu,
    initHeaderScroll,
    setupCodeBlocks,
    highlightActiveLink,
    initPortfolioFilter,
    initEmailCopy,
    initTocSpy
} from './utils.js';

document.addEventListener('DOMContentLoaded', () => {
    initThemeToggle();
    initHeaderScroll(
        document.getElementById('main-header'),
        document.getElementById('scroll-sentinel')
    );
    highlightActiveLink();
    initPortfolioFilter();
    setupCodeBlocks();
    initEmailCopy();
    initTocSpy();

    initMobileMenu(
        document.getElementById('hamburger-button'),
        document.getElementById('mobile-menu-overlay'),
        document.getElementById('close-mobile-menu'),
        document.querySelectorAll('.mobile-nav-link')
    );
});
