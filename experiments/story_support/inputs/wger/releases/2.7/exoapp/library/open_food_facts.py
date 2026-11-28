"""Open Food Facts lookups of wger 2.7: fetching a product by barcode (an effect
outside the app) and turning it into an ingredient and a serving unit.
"""

import datetime
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

KJ_PER_KCAL = 4.184
ODBL_LICENSE_ID = 5
SOURCE_NAME = 'Open Food Facts'
REQUIRED_NUTRIMENTS = ['proteins_100g', 'carbohydrates_100g', 'fat_100g']
MASS_PATTERN = re.compile(r'(?P<mass>\d+(?:[\.,]\d+)?)\s*(?P<unit>kg|g|mg)\b', re.IGNORECASE)
AMOUNT_AND_UNIT_PATTERN = re.compile(
    r'^\s*(?P<amount>\d+(?:[\.,]\d+)?)\s*(?P<unit>[^\d\(\),;\|][^\(\),;\|]*)$')
VOLUME_TO_GRAM = {'ml': 1, 'milliliter': 1, 'millilitre': 1, 'cl': 10, 'centiliter': 10,
                  'centilitre': 10, 'dl': 100, 'deciliter': 100, 'decilitre': 100,
                  'l': 1000, 'liter': 1000, 'litre': 1000}


def fetch_product(code: str, user_agent: str = 'wger Workout Manager', timeout: float = 3) -> dict | None:
    """Fetch a product from the Open Food Facts API by barcode; None when it is
    not found, the answer is not JSON, or the request times out or fails.

    Called by the app when a barcode search misses (nutrition_ingredient.C1).
    Basis: wger/nutrition/models/ingredient.py#Ingredient._fetch_off_product
    (openfoodfacts API client, timeout 3 s, wger user agent).
    """
    url = f'https://world.openfoodfacts.org/api/v2/product/{urllib.parse.quote(code)}.json'
    req = urllib.request.Request(url, headers={'User-Agent': user_agent})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode())
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None
    if data.get('status') != 1:
        return None
    return data.get('product')


def _mass_to_gram(match) -> int | None:
    mass = float(match.group('mass').replace(',', '.'))
    factor = {'kg': 1000, 'g': 1, 'mg': 0.001}.get(match.group('unit').lower())
    if factor is None or mass * factor <= 0:
        return None
    return int(round(mass * factor))


def extract_serving_size(serving_size: str, serving_word: str = 'Serving') -> tuple:
    """(gram, unit, amount) from an OFF serving size text such as
    '2 biscuits (25 g)' or '200 ml (206 g)'.

    Unit and amount come from the text without parentheses and masses (amount
    1 and the translated word for 'Serving' when nothing is left); gram is the
    first mass in parentheses, else the first mass anywhere, else None. The
    unit is cut to 200 characters.
    Basis: wger/nutrition/extract_info/off.py#extract_serving_size_data.
    """
    if not serving_size:
        return None, None, None
    amount, unit = 1.0, serving_word
    no_paren = re.sub(r'\([^\)]*\)', '', serving_size)
    candidate = re.sub(r'\s+', ' ', MASS_PATTERN.sub('', no_paren)).strip(' ,;-/').strip()
    if candidate:
        parsed = AMOUNT_AND_UNIT_PATTERN.match(candidate)
        if parsed:
            amount = float(parsed.group('amount').replace(',', '.'))
            unit = parsed.group('unit').strip()
        else:
            unit = candidate
    if amount <= 0:
        amount = 1.0
    if not unit:
        unit = serving_word
    paren = [g for c in re.findall(r'\(([^\)]*)\)', serving_size)
             for m in MASS_PATTERN.finditer(c) if (g := _mass_to_gram(m)) is not None]
    anywhere = [g for m in MASS_PATTERN.finditer(serving_size) if (g := _mass_to_gram(m)) is not None]
    gram = paren[0] if paren else (anywhere[0] if anywhere else None)
    return gram, unit[:200], amount


def derive_serving_gram(amount, unit) -> int | None:
    """Grams of a volume serving at 1 g/ml (ml, cl, dl, l and their spellings).
    Basis: wger/nutrition/models/ingredient.py#Ingredient._derive_serving_size_gram."""
    if not amount or not unit:
        return None
    factor = VOLUME_TO_GRAM.get(unit.strip().lower())
    if factor is None:
        return None
    return int(round(float(amount) * factor))


def serving_unit_name(amount: float, unit: str, portion_word: str = 'Portion') -> str:
    """'1 Portion (<amount> <unit>)' for amounts above 1, else the unit.
    Basis: wger/nutrition/models/ingredient.py#Ingredient.update_or_create_serving_unit_from_off."""
    return f'1 {portion_word} ({amount:g} {unit})' if amount > 1 else unit


def extract_ingredient(product: dict, language_id: int) -> dict:
    """The ingredient row for an OFF product; raises KeyError when code,
    nutriments, the three required nutrients, a name or energy are missing.

    Name: product_name, product_name_<lang>, product_name_en, else any
    product_name_*. Energy: energy-kcal_100g, else energy-kj_100g / 4.184.
    Vegan/vegetarian from ingredients_analysis_tags; nutriscore from
    nutrition_grades when a–e. License ODbL (5), author the editors joined by
    ', ' ('open food facts' when none). Also returns serving_size_* keys.
    The caller applies nutrition.ingredient_sanity_error before adding it.
    Basis: wger/nutrition/extract_info/off.py#extract_info_from_off.
    """
    if 'code' not in product or 'nutriments' not in product:
        raise KeyError('Missing required top-level key')
    n = product['nutriments']
    if not all(k in n for k in REQUIRED_NUTRIMENTS):
        raise KeyError('Missing required nutrition key')
    lang = product.get('lang', '')
    name = (product.get('product_name') or product.get(f'product_name_{lang}')
            or product.get('product_name_en'))
    if not name:
        for key, value in product.items():
            if key.startswith('product_name_') and value:
                name = value
                break
    if not name:
        raise KeyError('Missing required product name')
    if 'energy-kcal_100g' in n:
        energy = n['energy-kcal_100g']
    elif 'energy-kj_100g' in n:
        energy = n['energy-kj_100g'] / KJ_PER_KCAL
    else:
        raise KeyError('Energy is not available')
    code = product['code']
    vegan = vegetarian = None
    for tag in product.get('ingredients_analysis_tags', []):
        vegan = {'en:vegan': True, 'en:non-vegan': False}.get(tag, None if tag in (
            'en:vegan-status-unknown', 'en:maybe-vegan') else vegan)
        vegetarian = {'en:vegetarian': True, 'en:non-vegetarian': False}.get(tag, None if tag in (
            'en:vegetarian-status-unknown', 'en:maybe-vegetarian') else vegetarian)
    nutriscore = product.get('nutrition_grades')
    if nutriscore not in ('a', 'b', 'c', 'd', 'e'):
        nutriscore = None
    gram, unit, amount = extract_serving_size(product.get('serving_size', ''))
    brand = product.get('brands', '')
    common = product.get('generic_name', '')
    return {
        'remote_id': code, 'code': code, 'name': name[:200], 'language_id': language_id,
        'energy': energy, 'protein': n['proteins_100g'], 'carbohydrates': n['carbohydrates_100g'],
        'carbohydrates_sugar': n.get('sugars_100g'), 'fat': n['fat_100g'],
        'fat_saturated': n.get('saturated-fat_100g'), 'fiber': n.get('fiber_100g'),
        'sodium': n.get('sodium_100g'), 'source_name': SOURCE_NAME,
        'source_url': f'https://world.openfoodfacts.org/api/v2/product/{code}.json',
        'common_name': common[:200] if common is not None else None,
        'brand': brand[:200] if brand is not None else None,
        'license_id': ODBL_LICENSE_ID,
        'license_author': ', '.join(product.get('editors_tags', ['open food facts'])),
        'license_title': name[:200],
        'license_object_url': f'https://world.openfoodfacts.org/product/{code}/',
        'is_vegan': vegan, 'is_vegetarian': vegetarian, 'nutriscore': nutriscore,
        'serving_size_gram': gram, 'serving_size_unit': unit, 'serving_size_amount': amount,
    }


IMAGE_CHECK_INTERVAL = datetime.timedelta(weeks=12)
CC_BY_SA_3_LICENSE_ID = 1


def image_fetch_due(has_image: bool, source_url: str | None,
                    last_image_check: datetime.datetime | None, now: datetime.datetime) -> bool:
    """Whether a queued image fetch for an ingredient does anything: no picture
    yet, a source_url, and no look within the last 12 weeks.
    Basis: wger/nutrition/sync.py#fetch_ingredient_image."""
    if has_image or not source_url:
        return False
    return not (last_image_check and last_image_check + IMAGE_CHECK_INTERVAL > now)


def off_front_image(code: str, user_agent: str = 'wger Workout Manager') -> dict | None:
    """The Open Food Facts front picture of a product, or None: downloads the
    file of 'image_front_url' and returns {'bytes', 'file_name', 'license_id'
    (CC-BY-SA 3), 'license_title' 'Photo', 'license_author' (uploader),
    'license_author_url', 'license_object_url', 'size'}. Called by the app's
    image fetch (an effect outside the app).
    Basis: wger/nutrition/sync.py#fetch_image_from_off."""
    url = (f'https://world.openfoodfacts.org/api/v2/product/{urllib.parse.quote(code)}.json'
           '?fields=images,image_front_url')
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': user_agent}),
                                    timeout=30) as resp:
            product = json.loads(resp.read().decode()).get('product') or {}
        image_url = product.get('image_front_url')
        images = product.get('images')
        if not image_url or not images:
            return None
        key = image_url.rpartition('/')[2].partition('.')[0]
        image_id = images[key]['imgid']
        uploader = images[image_id]['uploader']
        with urllib.request.urlopen(urllib.request.Request(image_url, headers={'User-Agent': user_agent}),
                                    timeout=30) as resp:
            data = resp.read()
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, TypeError):
        return None
    query = urllib.parse.urlencode({'code': code, 'id': image_id})
    return {'bytes': data, 'file_name': os.path.basename(image_url), 'size': len(data),
            'license_id': CC_BY_SA_3_LICENSE_ID, 'license_title': 'Photo',
            'license_author': uploader,
            'license_author_url': f'https://world.openfoodfacts.org/photographer/{uploader}',
            'license_object_url': f'https://world.openfoodfacts.org/cgi/product_image.pl?{query}',
            'license_derivative_source_url': ''}


def wger_instance_image(base_url: str, ingredient_uuid: str,
                        user_agent: str = 'wger Workout Manager') -> dict | None:
    """The picture of an ingredient on the upstream wger instance, or None:
    reads /api/v2/ingredient-image/?ingredient__uuid=<uuid> and downloads the
    first result's file, keeping its uuid, size and license fields. Called by
    the app's image fetch when the instance downloads from wger.
    Basis: wger/nutrition/sync.py#fetch_image_from_wger_instance."""
    url = f'{base_url.rstrip("/")}/api/v2/ingredient-image/?' + urllib.parse.urlencode(
        {'ingredient__uuid': ingredient_uuid})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': user_agent}),
                                    timeout=30) as resp:
            result = json.loads(resp.read().decode())
        if not result.get('count'):
            return None
        info = result['results'][0]
        with urllib.request.urlopen(urllib.request.Request(info['image'], headers={'User-Agent': user_agent}),
                                    timeout=30) as resp:
            data = resp.read()
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, TypeError):
        return None
    return {'bytes': data, **{k: info.get(k) for k in (
        'uuid', 'size', 'license', 'license_title', 'license_object_url', 'license_author',
        'license_author_url', 'license_derivative_source_url')}}


def is_barcode_search(value: str) -> bool:
    """A name search that is tried as a barcode first: digits only, length 8,
    12, 13 or 14. Basis: wger/nutrition/api/filtersets.py#IngredientFilterSet.search_name_fulltext."""
    return value.isdigit() and len(value) in (8, 12, 13, 14)
