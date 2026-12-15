(function (root) {
    'use strict';

    const YOUTUBE_HOSTS = new Set([
        'youtube.com',
        'www.youtube.com',
        'm.youtube.com',
        'music.youtube.com',
        'youtu.be',
        'www.youtu.be',
        'youtube-nocookie.com',
        'www.youtube-nocookie.com',
    ]);

    const VIDEO_ID_RE = /^[A-Za-z0-9_-]{6,32}$/;

    function parseYouTubeStartSeconds(raw) {
        if (raw === null || raw === undefined) return 0;
        const val = String(raw).trim().toLowerCase();
        if (!val) return 0;

        if (/^\d+$/.test(val)) {
            return parseInt(val, 10);
        }

        const match = val.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$/);
        if (!match || (!match[1] && !match[2] && !match[3])) {
            return 0;
        }

        const hours = match[1] ? parseInt(match[1], 10) : 0;
        const minutes = match[2] ? parseInt(match[2], 10) : 0;
        const seconds = match[3] ? parseInt(match[3], 10) : 0;
        return hours * 3600 + minutes * 60 + seconds;
    }

    function parseYouTubeUrl(href) {
        if (!href || typeof href !== 'string') return null;

        let url;
        try {
            url = new URL(href);
        } catch (_err) {
            return null;
        }

        if (url.protocol !== 'http:' && url.protocol !== 'https:') {
            return null;
        }

        const host = url.hostname.toLowerCase();
        if (!YOUTUBE_HOSTS.has(host)) {
            return null;
        }

        const segments = url.pathname.split('/').filter(Boolean);
        let videoId = '';
        let isShorts = false;
        let isEmbedPath = false;

        if (host === 'youtu.be' || host === 'www.youtu.be') {
            videoId = segments[0] || '';
        } else if (url.pathname === '/watch' || url.pathname === '/watch/') {
            videoId = url.searchParams.get('v') || '';
        } else if (segments.length >= 2) {
            const prefix = segments[0].toLowerCase();
            if (prefix === 'shorts') {
                videoId = segments[1];
                isShorts = true;
            } else if (prefix === 'embed') {
                videoId = segments[1];
                isEmbedPath = true;
            } else if (prefix === 'live' || prefix === 'v') {
                videoId = segments[1];
            }
        }

        if (!videoId || !VIDEO_ID_RE.test(videoId)) {
            return null;
        }

        const startSeconds = parseYouTubeStartSeconds(
            url.searchParams.get('t') || url.searchParams.get('start')
        );

        let embedUrl =
            'https://www.youtube-nocookie.com/embed/' +
            encodeURIComponent(videoId) +
            '?autoplay=1&rel=0';
        if (startSeconds > 0) {
            embedUrl += '&start=' + startSeconds;
        }

        const isNoCookieHost =
            host === 'youtube-nocookie.com' || host === 'www.youtube-nocookie.com';
        let externalUrl = url.toString();
        if (isEmbedPath || isNoCookieHost) {
            externalUrl =
                'https://www.youtube.com/watch?v=' + encodeURIComponent(videoId);
            if (startSeconds > 0) {
                externalUrl += '&t=' + startSeconds + 's';
            }
        }

        return {
            videoId: videoId,
            isShorts: isShorts,
            startSeconds: startSeconds,
            embedUrl: embedUrl,
            externalUrl: externalUrl,
        };
    }

    function initVideoModal() {
        const dialog = document.getElementById('videoPlayerDialog');
        const titleEl = document.getElementById('videoPlayerDialogTitle');
        const frameWrap = document.getElementById('videoPlayerFrameWrap');
        const externalLink = document.getElementById('videoPlayerExternalLink');

        if (!dialog || !titleEl || !frameWrap || !externalLink) {
            return;
        }

        document.addEventListener('click', function (e) {
            if (
                e.defaultPrevented ||
                e.button !== 0 ||
                e.metaKey ||
                e.ctrlKey ||
                e.shiftKey ||
                e.altKey
            ) {
                return;
            }

            const link = e.target && e.target.closest ? e.target.closest('a[data-video-modal]') : null;
            if (!link || !link.href) return;

            const parsed = parseYouTubeUrl(link.href);
            if (!parsed) return;

            e.preventDefault();

            const titleText = (link.dataset.videoTitle || '').trim() || 'Vídeo demostrativo';
            titleEl.textContent = titleText;
            externalLink.setAttribute('href', parsed.externalUrl);

            dialog.classList.toggle('is-shorts', parsed.isShorts);
            frameWrap.classList.toggle('is-shorts', parsed.isShorts);

            const iframe = document.createElement('iframe');
            iframe.src = parsed.embedUrl;
            iframe.title = titleText + ' (YouTube)';
            iframe.className = 'w-full h-full border-0';
            iframe.allow =
                'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share';
            iframe.referrerPolicy = 'strict-origin-when-cross-origin';
            iframe.allowFullscreen = true;

            frameWrap.replaceChildren(iframe);

            if (!dialog.open) {
                dialog.showModal();
            }
        });

        dialog.addEventListener('close', function () {
            frameWrap.replaceChildren();
            dialog.classList.remove('is-shorts');
            frameWrap.classList.remove('is-shorts');
            dialog.returnValue = '';
        });

        externalLink.addEventListener('click', function () {
            setTimeout(function () {
                if (dialog.open) {
                    dialog.close();
                }
            }, 0);
        });
    }

    const api = {
        parseYouTubeStartSeconds: parseYouTubeStartSeconds,
        parseYouTubeUrl: parseYouTubeUrl,
    };

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }

    if (typeof root !== 'undefined') {
        root.EntrenoVideoModal = api;
    }

    if (typeof document !== 'undefined') {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', initVideoModal);
        } else {
            initVideoModal();
        }
    }
})(typeof window !== 'undefined' ? window : globalThis);
