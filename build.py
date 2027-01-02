import os
import sys

# Auto-detect virtualenv; re-execute via .venv if current interpreter is not in it
if sys.prefix == sys.base_prefix:
    venv_python = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.venv', 'bin', 'python')
    if os.path.exists(venv_python) and sys.executable != venv_python:
        os.execv(venv_python, [venv_python] + sys.argv)

import shutil
import json
import time
import hashlib
import re
import xml.etree.ElementTree as ET
import markdown
import feedparser
import requests
from jinja2 import Environment, FileSystemLoader
from bs4 import BeautifulSoup

# Optional WeasyPrint support
try:
    import weasyprint
except ImportError:
    weasyprint = None
    print("Warning: weasyprint not available. CV PDF will not be generated.")


class BuildConfig:
    """Configuration paths and settings for static site compilation."""
    BUILD_DIR = 'docs'
    TEMPLATES_DIR = 'templates'
    DATA_DIR = 'data'
    STATIC_DIR = 'static'
    PORTFOLIO_CONTENT_DIR = 'portfolio'
    POSTS_REDIRECT_DIR = os.path.join(BUILD_DIR, 'posts')
    MEDIUM_RSS_URL = 'https://medium.com/feed/@n4yuc4'
    LANGUAGES = ['en', 'tr']
    BASE_SITE_URL = 'https://n4yuc4.github.io'


def sync_source_mtime(output_path, *extra_sources):
    """Synchronizes output file mtime with the latest mtime among specified source dependencies."""
    sources = ['templates/base.html', 'templates/_macros.html'] + list(extra_sources)
    mtimes = [os.path.getmtime(p) for p in sources if os.path.exists(p)]
    mtime = max(mtimes) if mtimes else None
    if mtime:
        os.utime(output_path, (mtime, mtime))


class FeedFetcher:
    """Handles fetching and parsing of external RSS feeds."""
    @staticmethod
    def _clean_summary_text(raw_summary):
        """Extracts plain text from HTML feed summaries while keeping spacing between blocks."""
        if not raw_summary:
            return ''
        text = BeautifulSoup(raw_summary, 'html.parser').get_text(separator=' ', strip=True)
        return re.sub(r'\s+', ' ', text).strip()

    @staticmethod
    def fetch_medium_posts(rss_url, max_posts=5):
        print(f"Fetching Medium posts from: {rss_url}")
        feed = feedparser.parse(rss_url)
        
        if feed.bozo:
            print(f"Warning: feedparser reported a problem with the feed: {feed.bozo_exception}")

        posts = []
        entries = feed.entries if feed.entries else []
        for entry in entries[:max_posts]:
            try:
                published_date = time.strftime("%d %B %Y", entry.published_parsed)
            except (AttributeError, TypeError):
                published_date = "No date information"

            image_url = None
            content = entry.get('content', [{}])[0].get('value', entry.get('summary', ''))
            if content:
                soup = BeautifulSoup(content, 'html.parser')
                img_tag = soup.find('img')
                if img_tag:
                    image_url = img_tag.get('src')

            posts.append({
                'title': entry.get('title', 'Untitled Post'),
                'link': entry.get('link', '#'),
                'published': published_date,
                'summary': FeedFetcher._clean_summary_text(entry.get('summary', '')),
                'imageUrl': image_url
            })
        print(f"Found {len(posts)} posts.")
        return posts


class PublicationMetadataFetcher:
    """Fetches academic publication metadata from Crossref or arXiv APIs with local caching."""
    def __init__(self, cache_file):
        self.cache_file = cache_file
        self.cache = self._load_cache()
        self.cache_dirty = False
        self.session = requests.Session()

    def _load_cache(self):
        try:
            if os.path.exists(self.cache_file):
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception as e:
            print(f"Warning: Failed to load publications cache: {e}")
        return {}

    def save_cache(self):
        if self.cache_dirty:
            try:
                with open(self.cache_file, 'w', encoding='utf-8') as f:
                    json.dump(self.cache, f, ensure_ascii=False, indent=4)
                print("Publications cache updated.")
                self.cache_dirty = False
            except Exception as e:
                print(f"Warning: Failed to save publications cache: {e}")

    def fetch_metadata(self, url):
        if url in self.cache:
            return self.cache[url]

        print(f"Fetching metadata for: {url}")
        data = {'title': 'Unknown Title', 'authors': 'Unknown Authors', 'abstract': '', 'journal': '', 'year': '', 'link': url}

        try:
            if 'doi.org' in url:
                doi = url.split('doi.org/')[-1]
                response = self.session.get(f"https://api.crossref.org/works/{doi}", timeout=10)
                if response.status_code == 200:
                    item = response.json().get('message', {})
                    data['title'] = item.get('title', ['Unknown Title'])[0]
                    authors = [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in item.get('author', [])]
                    data['authors'] = ", ".join(authors)
                    data['journal'] = item.get('container-title', [''])[0]
                    try:
                        data['year'] = str(item.get('published-print', item.get('published-online', {})).get('date-parts', [['']])[0][0])
                    except (IndexError, AttributeError):
                        data['year'] = ''
                    abstract = item.get('abstract', '')
                    if abstract:
                        data['abstract'] = re.sub('<[^<]+?>', '', abstract).strip()
            
            elif 'arxiv.org' in url:
                arxiv_id = url.split('/abs/')[-1].split('/pdf/')[-1]
                response = self.session.get(f"http://export.arxiv.org/api/query?id_list={arxiv_id}", timeout=10)
                if response.status_code == 200:
                    root = ET.fromstring(response.text)
                    entry = root.find('{http://www.w3.org/2005/Atom}entry')
                    if entry is not None:
                        title_el = entry.find('{http://www.w3.org/2005/Atom}title')
                        data['title'] = title_el.text.strip().replace('\n', ' ') if title_el is not None else 'Unknown Title'
                        authors = [a.find('{http://www.w3.org/2005/Atom}name').text for a in entry.findall('{http://www.w3.org/2005/Atom}author')]
                        data['authors'] = ", ".join(authors)
                        summary_el = entry.find('{http://www.w3.org/2005/Atom}summary')
                        data['abstract'] = summary_el.text.strip().replace('\n', ' ') if summary_el is not None else ''
                        published_el = entry.find('{http://www.w3.org/2005/Atom}published')
                        data['year'] = published_el.text[:4] if published_el is not None else ''
                        data['journal'] = 'ArXiv'
            
            self.cache[url] = data
            self.cache_dirty = True
            return data
        except Exception as e:
            print(f"Error fetching {url}: {e}")
            return data


class PDFGenerator:
    """Handles CV PDF compilation from templates using WeasyPrint with optimization."""
    def __init__(self, jinja_env):
        self.env = jinja_env

    def generate_cv_pdf(self, cv_data, social_links, lang='en', t=None):
        if t is None:
            t = {}
        try:
            from weasyprint import HTML
            from PIL import Image as PILImage
            
            project_root = os.path.dirname(os.path.abspath(__file__))
            profile_src = cv_data.get('personalInfo', {}).get('profileImage', '')
            cv_profile_path = None

            try:
                # Pre-optimize profile image
                if profile_src:
                    src_path = os.path.join(project_root, BuildConfig.STATIC_DIR, profile_src)
                    if os.path.exists(src_path):
                        cv_profile_path = os.path.join(project_root, BuildConfig.STATIC_DIR, 'images', '_cv_profile.jpg')
                        os.makedirs(os.path.dirname(cv_profile_path), exist_ok=True)
                        with PILImage.open(src_path) as img:
                            img.convert('RGB').save(cv_profile_path, 'JPEG', quality=90, optimize=True)
                
                template = self.env.get_template('cv_pdf.html')
                html_content = template.render({'cv': cv_data, 'socialLinks': social_links, 'lang': lang, 't': t})
                
                if cv_profile_path and profile_src:
                    html_content = html_content.replace(
                        f'static/{profile_src}',
                        'static/images/_cv_profile.jpg'
                    )
                
                if lang == 'en':
                    pdf_path = os.path.join(BuildConfig.BUILD_DIR, 'Nazmi-Yucel-Can_CV_EN.pdf')
                else:
                    pdf_path = os.path.join(BuildConfig.BUILD_DIR, lang, f'Nazmi-Yucel-Can_CV_{lang.upper()}.pdf')
                    
                os.makedirs(os.path.dirname(pdf_path), exist_ok=True)
                
                HTML(string=html_content, base_url=project_root).write_pdf(
                    pdf_path,
                    pdf_tags=True,
                    custom_metadata=True,
                )
                
                cv_source = os.path.join(BuildConfig.DATA_DIR, 'cvData.json') if lang == 'en' else os.path.join(BuildConfig.DATA_DIR, lang, 'cvData.json')
                sync_source_mtime(pdf_path, 'templates/cv_pdf.html', cv_source, 'data/socialLinks.json', 'data/translations.json')
                pdf_size = os.path.getsize(pdf_path)
                print(f"Generated CV PDF ({lang}): {os.path.relpath(pdf_path)} ({pdf_size / 1024:.0f} KB)")
                return True
            finally:
                if cv_profile_path and os.path.exists(cv_profile_path):
                    os.remove(cv_profile_path)
        except Exception as e:
            print(f"Warning: CV PDF generation failed for {lang}: {e}")
            return False


class SiteBuilder:
    """Coordinates and executes the multi-language static site build process."""
    def __init__(self):
        self.env = Environment(loader=FileSystemLoader(BuildConfig.TEMPLATES_DIR))
        self.pdf_generator = PDFGenerator(self.env)

    @staticmethod
    def _remap_image_to_jpg(image_path):
        """Remaps PNG/JPEG image path references to build-optimized JPG versions."""
        if image_path:
            if image_path.endswith('.png'):
                return image_path[:-4] + '.jpg'
            if image_path.endswith('.jpeg'):
                return image_path[:-5] + '.jpg'
        return image_path

    @staticmethod
    def _compute_asset_version(*paths):
        """Computes a short deterministic SHA-256 content hash for static files or directories."""
        hasher = hashlib.sha256()
        entries = {}
        for path in paths:
            if os.path.isdir(path):
                for root, _, files in os.walk(path):
                    for name in files:
                        full_path = os.path.join(root, name)
                        rel_name = os.path.relpath(full_path, path).replace('\\', '/')
                        entries[os.path.abspath(full_path)] = (rel_name, full_path)
            elif os.path.isfile(path):
                entries[os.path.abspath(path)] = (os.path.basename(path), path)

        if not entries:
            return '1'

        for _, (rel_name, full_path) in sorted(entries.items(), key=lambda item: (item[1][0], item[0])):
            hasher.update(rel_name.encode('utf-8'))
            hasher.update(b'\x00')
            with open(full_path, 'rb') as f:
                for chunk in iter(lambda: f.read(65536), b''):
                    hasher.update(chunk)
            hasher.update(b'\x00')

        return hasher.hexdigest()[:8]

    def clean_build_directory(self):
        """Removes previously generated files while keeping the target directory available."""
        if os.path.exists(BuildConfig.BUILD_DIR):
            print(f"Cleaning build directory: '{BuildConfig.BUILD_DIR}'")
            for root, dirs, files in os.walk(BuildConfig.BUILD_DIR, topdown=False):
                for name in files:
                    file_path = os.path.join(root, name)
                    if not name.startswith('.fuse_hidden'):
                        try:
                            os.remove(file_path)
                        except OSError as e:
                            print(f"Warning: Could not remove {file_path}: {e}")
                for name in dirs:
                    dir_path = os.path.join(root, name)
                    try:
                        os.rmdir(dir_path)
                    except OSError:
                        pass
        os.makedirs(BuildConfig.BUILD_DIR, exist_ok=True)
        print(f"Ensured build directory exists: '{BuildConfig.BUILD_DIR}'")

    def copy_static_assets(self):
        """Copies static assets into build output and optimizes PNGs to progressive JPEGs."""
        if not os.path.exists(BuildConfig.STATIC_DIR):
            return

        shutil.copytree(BuildConfig.STATIC_DIR, os.path.join(BuildConfig.BUILD_DIR, BuildConfig.STATIC_DIR), dirs_exist_ok=True)
        print("Copied 'static' directory.")
        
        try:
            from PIL import Image
            # Optimize profile image as progressive JPEG
            profile_img_src = os.path.join(BuildConfig.STATIC_DIR, 'images', 'profile.jpeg')
            profile_img_target = os.path.join(BuildConfig.BUILD_DIR, 'static', 'images', 'profile.jpg')
            if os.path.exists(profile_img_src):
                with Image.open(profile_img_src) as img:
                    rgb = img.convert('RGB')
                    rgb.thumbnail((512, 512))
                    rgb.save(profile_img_target, 'JPEG', quality=85, optimize=True, progressive=True)
                copied_profile_jpeg = os.path.join(BuildConfig.BUILD_DIR, 'static', 'images', 'profile.jpeg')
                if os.path.exists(copied_profile_jpeg):
                    os.remove(copied_profile_jpeg)
                print("Optimized profile image to progressive JPEG.")

            # Optimize portfolio PNG images to progressive JPEG
            portfolio_dir = os.path.join(BuildConfig.BUILD_DIR, 'static', 'images', 'portfolio-images')
            if os.path.exists(portfolio_dir):
                for root, _, files in os.walk(portfolio_dir):
                    for f in files:
                        if f.lower().endswith('.png'):
                            full_png = os.path.join(root, f)
                            full_jpg = os.path.splitext(full_png)[0] + '.jpg'
                            with Image.open(full_png) as img:
                                rgb = img.convert('RGB')
                                rgb.save(full_jpg, 'JPEG', quality=85, optimize=True, progressive=True)
                print("Optimized portfolio images to progressive JPEG.")
        except ImportError:
            print("Pillow not installed. Skipping image optimization.")
        except Exception as e:
            print(f"Warning: Failed to optimize image: {e}")

    def generate_redirect_pages(self):
        """Generates redirect HTML pages for legacy post slugs."""
        print("Generating redirect pages...")
        redirects_file = os.path.join(BuildConfig.DATA_DIR, 'redirects.json')
        redirects_data = self._read_json_file(redirects_file)
        if redirects_data:
            os.makedirs(BuildConfig.POSTS_REDIRECT_DIR, exist_ok=True)
            redirect_template_str = """<!DOCTYPE html>
<html>
<head>
    <title>This page has moved</title>
    <link rel="canonical" href="{{ url }}"/>
    <meta http-equiv="refresh" content="0; url={{ url }}">
</head>
<body>
    <p>This page has moved. If you are not redirected automatically, follow this <a href="{{ url }}">link</a>.</p>
</body>
</html>"""
            redirect_template = self.env.from_string(redirect_template_str)
            default_url = redirects_data.get('default', '/')
            for slug, new_url in redirects_data.get('posts', {}).items():
                target_url = new_url if new_url else default_url
                html_content = redirect_template.render(url=target_url)
                redirect_path = os.path.join(BuildConfig.POSTS_REDIRECT_DIR, f"{slug}.html")
                with open(redirect_path, 'w', encoding='utf-8') as f:
                    f.write(html_content)
                sync_source_mtime(redirect_path, redirects_file)
            print(f"Generated {len(redirects_data.get('posts', {}))} redirect pages.")

    def _read_json_file(self, file_path):
        try:
            if os.path.exists(file_path):
                with open(file_path, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception as e:
            print(f"Warning: Error reading {file_path}: {e}")
        return None

    def _read_md_file(self, file_path):
        try:
            if os.path.exists(file_path):
                with open(file_path, 'r', encoding='utf-8') as f:
                    return f.read()
        except Exception as e:
            print(f"Warning: Error reading {file_path}: {e}")
        return ""

    @staticmethod
    def _extract_fenced_code_langs(md_content):
        """Extracts ordered language labels from fenced code blocks in Markdown."""
        langs = []
        in_fence = False
        fence_char = ''
        fence_len = 0
        for line in md_content.splitlines():
            stripped = line.lstrip()
            if not in_fence:
                match = re.match(r'^(`{3,}|~{3,})\s*([^\s`~]+)?', stripped)
                if match:
                    in_fence = True
                    fence_char = match.group(1)[0]
                    fence_len = len(match.group(1))
                    lang_info = (match.group(2) or '').strip()
                    langs.append(lang_info.lower())
            else:
                if re.match(rf'^{re.escape(fence_char)}{{{fence_len},}}\s*$', stripped):
                    in_fence = False
                    fence_char = ''
                    fence_len = 0
        return langs

    @staticmethod
    def _split_paragraphs(text):
        """Splits plain multi-paragraph text on blank lines while leaving HTML blocks intact."""
        if not text or '<p' in text.lower():
            return []
        return [chunk.strip() for chunk in re.split(r'\n\s*\n', text) if chunk.strip()]

    @staticmethod
    def _get_image_dimensions(image_path):
        """Returns (width, height) for a static image path, checking PNG/JPEG source fallbacks."""
        if not image_path:
            return (None, None)
        candidates = [os.path.join(BuildConfig.STATIC_DIR, image_path)]
        if image_path.endswith('.jpg'):
            candidates.append(os.path.join(BuildConfig.STATIC_DIR, image_path[:-4] + '.png'))
            candidates.append(os.path.join(BuildConfig.STATIC_DIR, image_path[:-4] + '.jpeg'))
        for candidate in candidates:
            if os.path.exists(candidate):
                try:
                    from PIL import Image
                    with Image.open(candidate) as img:
                        return img.size
                except Exception:
                    return (None, None)
        return (None, None)

    @staticmethod
    def _normalize_detail_headings(html_content):
        """Removes a redundant leading H1 and demotes remaining H1 tags to H2 for valid hierarchy."""
        if not html_content:
            return html_content
        soup = BeautifulSoup(html_content, 'html.parser')
        h1_tags = soup.find_all('h1')
        if h1_tags:
            first_heading = soup.find(['h1', 'h2', 'h3', 'h4', 'h5', 'h6'])
            if first_heading and first_heading.name == 'h1':
                h1_tags[0].decompose()
                h1_tags = h1_tags[1:]
            for h1_tag in h1_tags:
                h1_tag.name = 'h2'
        return str(soup)

    @staticmethod
    def _slugify_heading(text):
        """Converts heading text (including Turkish characters) into a clean URL anchor slug."""
        tr_map = str.maketrans({
            'ç': 'c', 'Ç': 'c',
            'ğ': 'g', 'Ğ': 'g',
            'ı': 'i', 'İ': 'i', 'I': 'i',
            'ö': 'o', 'Ö': 'o',
            'ş': 's', 'Ş': 's',
            'ü': 'u', 'Ü': 'u',
        })
        normalized = text.translate(tr_map).lower()
        slug = re.sub(r'[^a-z0-9]+', '-', normalized).strip('-')
        return slug or 'section'

    @classmethod
    def _prepare_detail_content(cls, html_content, hero_image_url=None):
        """Normalizes headings, strips duplicate hero image, builds TOC, and wraps tables."""
        normalized_html = cls._normalize_detail_headings(html_content)
        if not normalized_html:
            return '', []

        soup = BeautifulSoup(normalized_html, 'html.parser')

        # Drop first body image if it duplicates the page hero image
        if hero_image_url:
            normalized_hero = f"/static/{hero_image_url.lstrip('/')}".replace('.png', '.jpg')
            first_img = soup.find('img')
            if first_img:
                src = (first_img.get('src') or '').replace('.png', '.jpg')
                if src == normalized_hero:
                    parent = first_img.parent
                    first_img.decompose()
                    if parent and parent.name == 'p' and not parent.get_text(strip=True) and not parent.find():
                        parent.decompose()

        # Assign unique IDs to H2/H3 headings and collect TOC items
        toc = []
        used_ids = {}
        for heading in soup.find_all(['h2', 'h3']):
            text = heading.get_text(' ', strip=True)
            if not text:
                continue
            base_id = heading.get('id') or cls._slugify_heading(text)
            count = used_ids.get(base_id, 0) + 1
            used_ids[base_id] = count
            unique_id = base_id if count == 1 else f"{base_id}-{count}"
            heading['id'] = unique_id
            toc.append({
                'id': unique_id,
                'text': text,
                'level': int(heading.name[1]),
            })

        # Wrap tables in a keyboard-accessible horizontal scroll container
        for table in soup.find_all('table'):
            if table.parent and table.parent.name == 'div' and 'table-scroll' in (table.parent.get('class') or []):
                continue
            wrapper = soup.new_tag('div', attrs={
                'class': 'table-scroll',
                'tabindex': '0',
                'role': 'region',
                'aria-label': 'Scrollable table',
            })
            table.wrap(wrapper)

        return str(soup), toc

    def _convert_markdown_to_html(self, md_content):
        md_content = re.sub(r'(/static/images/portfolio-images/.*?)\.png', r'\1.jpg', md_content)
        fence_langs = self._extract_fenced_code_langs(md_content)
        html = markdown.markdown(
            md_content,
            extensions=['fenced_code', 'codehilite', 'tables'],
            extension_configs={'codehilite': {'guess_lang': False, 'css_class': 'codehilite'}},
        )
        if fence_langs:
            soup = BeautifulSoup(html, 'html.parser')
            code_blocks = soup.find_all('div', class_='codehilite')
            if len(code_blocks) == len(fence_langs):
                for block, lang_label in zip(code_blocks, fence_langs):
                    if lang_label:
                        block['data-lang'] = lang_label
                html = str(soup)
        return html

    def render_template(self, template_name, output_path, context=None, sources=None, output_dir=BuildConfig.BUILD_DIR):
        if context is None:
            context = {}
        if sources is None:
            sources = []

        template = self.env.get_template(template_name)
        html_content = template.render(context)
        
        full_path = os.path.join(output_dir, output_path)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        
        with open(full_path, 'w', encoding='utf-8') as f:
            f.write(html_content)
        
        sync_source_mtime(full_path, os.path.join(BuildConfig.TEMPLATES_DIR, template_name), *sources)

    def _get_lang_file_path(self, filename, lang):
        if lang == 'en':
            return os.path.join(BuildConfig.DATA_DIR, filename)
        lang_path = os.path.join(BuildConfig.DATA_DIR, lang, filename)
        if os.path.exists(lang_path):
            return lang_path
        return os.path.join(BuildConfig.DATA_DIR, filename)

    def _prepare_build_directory(self):
        """Prepares build directory, static assets, and auxiliary files."""
        self.clean_build_directory()
        self.copy_static_assets()
        with open(os.path.join(BuildConfig.BUILD_DIR, '.nojekyll'), 'w') as f:
            pass
        self.generate_redirect_pages()

    def _load_publications(self):
        """Loads and caches academic publication metadata."""
        pub_urls_file = os.path.join(BuildConfig.DATA_DIR, 'publications.json')
        publication_urls = self._read_json_file(pub_urls_file) or []
        cache_path = os.path.join(BuildConfig.DATA_DIR, '.publications_cache.json')
        pub_fetcher = PublicationMetadataFetcher(cache_path)
        
        publications_items = []
        if publication_urls:
            print(f"Processing {len(publication_urls)} publication links...")
            for url in publication_urls:
                pub_data = pub_fetcher.fetch_metadata(url)
                publications_items.append(pub_data)
            pub_fetcher.save_cache()
        return publications_items

    def _load_medium_posts(self):
        """Fetches latest blog posts from Medium RSS feed."""
        return FeedFetcher.fetch_medium_posts(BuildConfig.MEDIUM_RSS_URL)

    @staticmethod
    def _calculate_canonical_urls(output_path, lang):
        """Calculates canonical and hreflang URLs for SEO."""
        base = BuildConfig.BASE_SITE_URL
        if output_path == 'index.html':
            canonical_en_url = f"{base}/"
            canonical_tr_url = f"{base}/tr/"
        else:
            canonical_en_url = f"{base}/{output_path}"
            canonical_tr_url = f"{base}/tr/{output_path}"

        return {
            'canonical_en_url': canonical_en_url,
            'canonical_tr_url': canonical_tr_url,
            'canonical_x_default_url': canonical_en_url,
            'canonical_url': canonical_tr_url if lang == 'tr' else canonical_en_url
        }

    def _render_legal_pages(self, lang, privacy_data, terms_data, seo_data, render_lang_template):
        """Renders privacy policy and terms of use legal pages."""
        legal_pages = [
            ('privacy', privacy_data, 'privacy-policy-section', self._get_lang_file_path('privacyPolicyData.json', lang), self._get_lang_file_path('privacy.md', lang)),
            ('terms', terms_data, 'terms-of-use-section', self._get_lang_file_path('termsOfUseData.json', lang), self._get_lang_file_path('terms.md', lang)),
        ]
        for page_key, page_data, section_id, data_json, content_md in legal_pages:
            if page_data and 'contentFile' in page_data:
                md_content = self._read_md_file(content_md)
                html_content = self._normalize_detail_headings(self._convert_markdown_to_html(md_content))
                render_lang_template('_legal_page.html', f'{page_key}.html', {
                    'data': {'title': page_data.get('title', 'Legal Page'), 'content': html_content},
                    'section_id': section_id,
                    'seo': seo_data.get(page_key, {}),
                }, sources=[data_json, content_md, self._get_lang_file_path('seoData.json', lang)])

    def _render_portfolio_details(self, lang, portfolio_items, seo_data, render_lang_template):
        """Renders individual portfolio item detail pages."""
        print(f"Rendering portfolio detail pages for {lang}...")
        for item in portfolio_items:
            slug = item.get('slug')
            md_file_path = item.get('detailFile')
            if slug and md_file_path:
                if os.path.exists(md_file_path):
                    full_md_path = md_file_path
                else:
                    fallback_path = os.path.join('portfolio', os.path.basename(md_file_path))
                    print(f"Warning: {md_file_path} not found, falling back to {fallback_path}")
                    full_md_path = fallback_path
                    
                portfolio_md_content = self._read_md_file(full_md_path)
                raw_html = self._convert_markdown_to_html(portfolio_md_content)
                item['content'], item['toc'] = self._prepare_detail_content(
                    raw_html,
                    hero_image_url=item.get('imageUrl'),
                )
                
                item_seo = seo_data.get('portfolio', {}).copy()
                item_seo['title'] = f"{item.get('title', 'Project')} - N4YuC4"
                if item.get('description'):
                    item_seo['description'] = item['description']

                render_lang_template(
                    'portfolio_detail.html',
                    os.path.join('portfolio', f"{slug}.html"),
                    {'item': item, 'seo': item_seo, 'has_code': True},
                    sources=[full_md_path, self._get_lang_file_path('portfolioItems.json', lang), self._get_lang_file_path('seoData.json', lang)]
                )
        print(f"Rendered {len(portfolio_items)} portfolio detail pages for {lang}.")

    def _build_language(self, lang, publications_items, medium_posts, ui_translations):
        """Builds static pages and CV PDF for a specific language."""
        print(f"\n--- Building site for language: {lang} ---")
        
        lang_prefix = "" if lang == 'en' else f"/{lang}"
        output_dir = BuildConfig.BUILD_DIR if lang == 'en' else os.path.join(BuildConfig.BUILD_DIR, lang)
        os.makedirs(output_dir, exist_ok=True)

        def get_file(fname):
            return self._get_lang_file_path(fname, lang)

        # Read localized JSON datasets
        about_data = self._read_json_file(get_file('aboutPageData.json')) or {}
        contact_data = self._read_json_file(get_file('contactPageData.json')) or {}
        privacy_data = self._read_json_file(get_file('privacyPolicyData.json')) or {}
        terms_data = self._read_json_file(get_file('termsOfUseData.json')) or {}
        seo_data = self._read_json_file(get_file('seoData.json')) or {}
        cv_data = self._read_json_file(get_file('cvData.json')) or {}
        social_links = self._read_json_file(get_file('socialLinks.json')) or {}
        portfolio_items = self._read_json_file(get_file('portfolioItems.json')) or []

        # Remap PNG image paths to progressive JPEG and attach intrinsic dimensions
        if about_data.get('profileImageUrl'):
            about_data['profileImageUrl'] = self._remap_image_to_jpg(about_data['profileImageUrl'])
            pw, ph = self._get_image_dimensions(about_data['profileImageUrl'])
            if pw and ph:
                about_data['profileImageWidth'] = pw
                about_data['profileImageHeight'] = ph
        if about_data.get('content'):
            about_data['paragraphs'] = self._split_paragraphs(about_data['content'])

        all_tags = []
        for item in portfolio_items:
            item['imageUrl'] = self._remap_image_to_jpg(item.get('imageUrl', ''))
            iw, ih = self._get_image_dimensions(item['imageUrl'])
            if iw and ih:
                item['imageWidth'] = iw
                item['imageHeight'] = ih
            raw_tech = item.get('techStack', '')
            item['tags'] = [t.strip() for t in raw_tech.split(',') if t.strip()]
            for tag in item['tags']:
                if tag not in all_tags:
                    all_tags.append(tag)

        # Auto-populate CV with projects and publications if not explicitly provided
        if cv_data:
            if 'projects' not in cv_data and 'projeler' not in cv_data:
                cv_data['projects'] = [
                    {
                        'title': item.get('title', ''),
                        'description': item.get('description', ''),
                        'techStack': item.get('techStack', ''),
                        'slug': item.get('slug', ''),
                        'links': item.get('links', [])
                    }
                    for item in portfolio_items
                ]
            elif 'projeler' in cv_data and 'projects' not in cv_data:
                cv_data['projects'] = cv_data['projeler']

            if 'technicalProfile' in cv_data and 'professionalSummary' not in cv_data:
                cv_data['professionalSummary'] = cv_data['technicalProfile']

            cv_data['publications'] = publications_items

        t = ui_translations.get(lang, {})
        js_version = self._compute_asset_version(os.path.join(BuildConfig.STATIC_DIR, 'js'))
        css_version = self._compute_asset_version(os.path.join(BuildConfig.STATIC_DIR, 'css'))
        common_context = {
            'lang': lang,
            'lang_prefix': lang_prefix,
            't': t,
            'socialLinks': social_links,
            'js_version': js_version,
            'css_version': css_version,
            'has_code': False
        }

        def render_lang_template(template_name, output_path, page_context=None, sources=None):
            if page_context is None:
                page_context = {}
            if sources is None:
                sources = []

            full_context = common_context.copy()
            full_context.update(page_context)
            full_context['current_page'] = output_path
            full_context.update(self._calculate_canonical_urls(output_path, lang))

            self.render_template(template_name, output_path, full_context, sources=sources, output_dir=output_dir)

        print(f"Rendering templates for {lang}...")
        render_lang_template('home.html', 'index.html', {
            'about': about_data,
            'portfolio': portfolio_items,
            'posts': medium_posts[:3],
            'publications': publications_items[:3],
            'seo': seo_data.get('home', {}),
        }, sources=[get_file('aboutPageData.json'), get_file('portfolioItems.json'), 'data/socialLinks.json', get_file('seoData.json')])
        
        render_lang_template('about.html', 'about.html', {
            'data': about_data,
            'seo': seo_data.get('about', {}),
        }, sources=[get_file('aboutPageData.json'), 'data/socialLinks.json', get_file('seoData.json')])
        
        render_lang_template('contact.html', 'contact.html', {
            'data': contact_data,
            'seo': seo_data.get('contact', {}),
        }, sources=[get_file('contactPageData.json'), 'data/socialLinks.json', get_file('seoData.json')])
        
        render_lang_template('portfolio.html', 'portfolio.html', {
            'items': portfolio_items,
            'all_tags': all_tags,
            'seo': seo_data.get('portfolio', {}),
        }, sources=[get_file('portfolioItems.json'), get_file('seoData.json')])
        
        render_lang_template('publications.html', 'publications.html', {
            'items': publications_items,
            'seo': seo_data.get('publications', {}),
        }, sources=['data/publications.json', get_file('seoData.json')])
        
        render_lang_template('blog.html', 'blog.html', {
            'posts': medium_posts,
            'seo': seo_data.get('blog', {}),
        }, sources=[get_file('seoData.json')])

        self._render_legal_pages(lang, privacy_data, terms_data, seo_data, render_lang_template)

        # CV PDF Generation
        print(f"Generating CV PDF for {lang}...")
        if cv_data:
            self.pdf_generator.generate_cv_pdf(cv_data, social_links, lang=lang, t=t)

        # Portfolio Details
        self._render_portfolio_details(lang, portfolio_items, seo_data, render_lang_template)

    def _generate_sitemap(self):
        """Generates sitemap.xml for all produced HTML pages."""
        print("\nGenerating sitemap...")
        try:
            from sitemap_generator import Sitemap
            Sitemap()
            print("sitemap.xml successfully generated.")
        except Exception as e:
            print(f"Error during sitemap generation: {e}")

    def run(self):
        """Executes full static site build pipeline."""
        print("Starting static site build...")
        self._prepare_build_directory()
        
        publications_items = self._load_publications()
        medium_posts = self._load_medium_posts()
        ui_translations = self._read_json_file(os.path.join(BuildConfig.DATA_DIR, 'translations.json')) or {}

        for lang in BuildConfig.LANGUAGES:
            self._build_language(lang, publications_items, medium_posts, ui_translations)

        self._generate_sitemap()
        print("\nBuild process complete.")
        print(f"Static site is available in '{BuildConfig.BUILD_DIR}' folder.")


if __name__ == "__main__":
    builder = SiteBuilder()
    builder.run()
