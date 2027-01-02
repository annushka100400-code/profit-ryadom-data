"""Create a neutral editorial digest from the verified short-shift catalogue."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import re

ROUTE = '/podrabotka-today.html'

def rows(now=None):
    now = now or datetime.now(timezone.utc)
    try:
        feed = json.loads(Path('vacancies/short-shifts.json').read_text(encoding='utf-8'))
        checked = datetime.fromisoformat(feed['checkedAt'].replace('Z','+00:00'))
        if feed['schemaVersion'] != 1 or not timedelta(0) <= now-checked <= timedelta(hours=24):
            return []
        items = []
        ids = set()
        for x in feed['items']:
            if x['source'] != 'MyGig' or not re.fullmatch(r'[a-f0-9]{24}', x['id']) or x['url'] != 'https://mygig.ru/perm/vacancies/'+x['id'] or x['id'] in ids:
                return []
            ids.add(x['id'])
            start = datetime.fromisoformat(x['expiresAt'])
            if now+timedelta(hours=3) <= start <= now+timedelta(days=7):
                if not all(isinstance(x[k],str) and 0 < len(x[k]) <= 180 and not re.search(r'[\r\n<>]',x[k]) for k in ('title','price','meta','tag')):
                    return []
                items.append((start,x))
        if not items:
            return []
        items.sort(key=lambda t: t[0])
        selected = [x for _,x in items[:3]]
        local = ZoneInfo('Asia/Yekaterinburg')
        key = 'short-shifts-'+now.astimezone(local).strftime('%Y%m%d')+'-'+hashlib.sha256('|'.join(x['id']+x['price'] for x in selected).encode()).hexdigest()[:10]
        # Never repost the same listing mix just because a date changed.
        key = 'short-shifts-'+hashlib.sha256('|'.join(x['id']+x['price'] for x in selected).encode()).hexdigest()[:16]
        body = 'В Перми в открытом календаре разовых смен проверены следующие варианты:\n' + '\n'.join('• '+x['tag']+': '+x['price']+', '+x['meta'] for x in selected) + '\n\nНаличие места и условия уточняйте в карточках. Подборка по официальному каталогу MyGig; не обещаем трудоустройство. На странице — также варианты онлайн.'
        return [(key, body)]
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return []

def vk_rows():
    return [(key,'ПОДРАБОТКИ · ПЕРМЬ','Свежие смены|на несколько часов','Проверяйте условия и оплату',body,ROUTE,'Открыть подборку','calendar','#173F55','#80DCE0','#F4FFFF','#255B73') for key,body in rows()]

def telegram_rows():
    return [(key,'Свежие подработки в Перми\n\n'+body) for key,body in rows()]
