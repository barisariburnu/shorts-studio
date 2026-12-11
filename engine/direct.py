"""Headless API clients for the verified Ayetlerden Hikayeler accounts."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from . import core, spool, video
import json
from sys import float_info
import re
from urllib import error, parse, request


PAGE_ID = '1562294896957649'
PAGE_NAME = 'Ayetlerden Hikayeler'
GRAPH_VERSION = 'v27.0'
GRAPH = f'https://graph.facebook.com/{GRAPH_VERSION}'
ISTANBUL = ZoneInfo('Europe/Istanbul')


class ApiFailure(ValueError):
    pass


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api(url, method='GET', *, token=None, data=None, headers=None):
    headers = dict(headers or {})
    if token:
        headers['Authorization'] = f'Bearer {token}'
    req = request.Request(url, data=data, headers=headers, method=method)
    try:
        with request.build_opener(NoRedirect()).open(req, timeout=120) as response:
            result = json.load(response)
    except error.HTTPError as failure:
        try:
            detail = json.load(failure).get('error')
            code = detail.get('code') if isinstance(detail, dict) else None
        except (ValueError, AttributeError):
            code = None
        suffix = f', API kodu {code}' if isinstance(code, int) else ''
        raise ApiFailure(f'{parse.urlsplit(url).hostname}: HTTP {failure.code}{suffix}.') from None
    except (error.URLError, TimeoutError, OSError, ValueError):
        raise ApiFailure(f'{parse.urlsplit(url).hostname}: API yanıtı alınamadı veya okunamadı.') from None
    if not isinstance(result, dict) or result.get('error'):
        raise ApiFailure(f'{parse.urlsplit(url).hostname}: API isteği başarısız.')
    return result


def graph(path, token=None, *, method='GET', **params):
    encoded = parse.urlencode(params)
    url = f'{GRAPH}/{path}'
    if method == 'GET':
        return api(f'{url}?{encoded}' if encoded else url, token=token)
    return api(url, method, token=token, data=encoded.encode('utf-8'),
               headers={'Content-Type': 'application/x-www-form-urlencoded'})


def numeric_id(value):
    value = str(value)
    if not re.fullmatch(r'[0-9]+', value):
        raise ApiFailure('Platform geçerli bir sayısal kimlik döndürmedi.')
    return value


def insights(env, post_id):
    """Fetch both lifetime metrics in one read using the stored Meta video ID."""
    token = env.get('AYET_FACEBOOK_TOKEN')
    if not token:
        raise ApiFailure('Meta Sayfa yetkisi eksik.')
    metrics = {'post_video_view_time': 'Minutes watched', 'fb_reels_total_plays': 'Plays'}
    response = graph(f'{numeric_id(post_id)}/video_insights', token, metric=','.join(metrics))
    data = response.get('data')
    if not isinstance(data, list):
        return []
    observations = []
    for name, label in metrics.items():
        rows = [row for row in data if isinstance(row, dict) and row.get('name') == name
                and row.get('period') == 'lifetime']
        if len(rows) != 1:
            continue
        points = rows[0].get('values')
        if not isinstance(points, list) or len(points) != 1 or not isinstance(points[0], dict):
            continue
        total = points[0].get('value')
        if type(total) not in (int, float) or not 0 <= total <= float_info.max:
            continue
        if name == 'post_video_view_time':
            total = total / 60_000
        elif total != int(total):
            continue
        observations.append({'label': label, 'data': [{'total': total}]})
    return observations


def verify_facebook(token):
    page = graph('me', token, fields='id,name,is_published')
    if page.get('id') != PAGE_ID or page.get('name') != PAGE_NAME or page.get('is_published') is not True:
        raise ApiFailure('Facebook belirteci yayımlanmış Ayetlerden Hikayeler Sayfasına ait değil.')


def facebook_upload(remote_id, token, media):
    size = str(media.stat().st_size)
    with media.open('rb') as content:
        result = api(f'https://rupload.facebook.com/video-upload/{GRAPH_VERSION}/{numeric_id(remote_id)}',
                     'POST', data=content, headers={'Authorization': f'OAuth {token}', 'offset': '0',
                     'file_size': size, 'Content-Length': size, 'Content-Type': 'application/octet-stream'})
    if result.get('success') is not True:
        raise ApiFailure('Meta video aktarımını kabul etmedi.')


def facebook_status(token, remote_id, *, due=None):
    item = graph(numeric_id(remote_id), token, fields='id,status,permalink_url')
    state = item.get('status') or {}
    if state.get('video_status') == 'error':
        raise ApiFailure('Facebook video işlemesini başarısız gösteriyor.')
    phase = state.get('publishing_phase') or {}
    publish_status = phase.get('publish_status')
    publish_time = phase.get('publish_time')
    if publish_status == 'scheduled':
        planned = datetime.fromisoformat(publish_time) if publish_time else None
        if due and planned and planned != datetime.fromisoformat(due):
            raise ApiFailure('Meta takvimindeki saat beklenen yayın saatiyle eşleşmedi.')
        if planned:
            return {'status': 'planlandı', 'id': str(remote_id), 'dueAt': planned.astimezone(ISTANBUL).isoformat()}
        return {'status': 'işleniyor', 'id': str(remote_id)}
    permalink = parse.urljoin('https://www.facebook.com', item.get('permalink_url') or '')
    link = parse.urlsplit(permalink)
    if (state.get('video_status') == 'ready' and phase.get('status') == 'complete' and
            (publish_status == 'published' or (publish_status is None and due is None)) and
            link.scheme=="https" and link.hostname in {'facebook.com', 'www.facebook.com'} and
            re.search(r"/(?:reel|videos|video|posts)/[\w-]+|^/\d+_\d+/?$",link.path)):
        return {'status': 'platforma ulaştı', 'id': str(remote_id), 'url': permalink,
                **({'publishedAt': publish_time} if publish_time else {})}
    return {'status': 'işleniyor', 'id': str(remote_id)}


def facebook_receipt(token, state):
    result = facebook_status(token, state['remoteId'], due=state.get('dueAt'))
    if state.get('postId'):
        result['postId'] = state['postId']
    return result


def send_facebook(config, media, title, caption, state, persist, *, due=None):
    token = config['facebookToken']
    if not state.get('remoteId'):
        response = graph(f'{PAGE_ID}/video_reels', token, method='POST', upload_phase='start')
        persist(remoteId=numeric_id(response.get('video_id')))
    remote_id = state['remoteId']
    if state.get('submissionStarted'):
        return facebook_receipt(token, state)
    if not state.get('transferred'):
        facebook_upload(remote_id, token, media)
        persist(transferred=True)
    settings = {'video_state': 'PUBLISHED'}
    if due is not None:
        if due - core.now() <= timedelta(minutes=10):
            raise ApiFailure('Meta Reels planı için yayın saatine 10 dakikadan fazla kalmalı.')
        settings.update(video_state='SCHEDULED', scheduled_publish_time=int(due.timestamp()))
    persist(submissionStarted=True, dueAt=due.isoformat() if due else None)
    finish = graph(f'{PAGE_ID}/video_reels', token, method='POST', video_id=remote_id, upload_phase='finish',
                   description=caption, title=title, is_ai_generated='true', **settings)
    if finish.get('success') is not True:
        raise ApiFailure('Facebook yayın isteği doğrulanamadı. Aynı aktarımın durumunu kontrol edin.')
    persist(postId=finish.get('post_id'))
    return facebook_receipt(token, state)



def discover(env):
    """Verify only the approved Facebook page before enabling direct uploads."""
    if not env.get('AYET_FACEBOOK_TOKEN'):
        raise ApiFailure('Meta Sayfa yetkisi eksik.')
    verify_facebook(env['AYET_FACEBOOK_TOKEN'])
    return {'facebook': PAGE_ID}


def _shared_media(work, job):
    """Use exactly the same verified MP4 as the other publishing destinations."""
    try:
        spool.ayet_duration(job.get('duration', 40))
    except ValueError as exc:
        raise ApiFailure(str(exc)) from exc
    media = work / 'video.mp4'
    if work.is_symlink() or media.is_symlink():
        raise ApiFailure('Bağlantılı medya kullanılamaz.')
    # Older jobs have no duration field. Their master is checked by programs.advance.
    if 'duration' in job or 'digest' in job:
        if not job.get('digest') or not media.is_file() or video.digest(media) != job['digest']:
            raise ApiFailure('Yayın dosyası doğrulanamadı.')
    return media


def dispatch(platform, account, env, work, job, entry, save):
    """Advance only one channel-bound receipt. Never repeat an ambiguous mutation."""
    due=datetime.fromisoformat(entry['slot'])
    data=job['script']
    title=data['title']
    caption=(title+'\n\n'+data['description'])[:2000]
    def persist(**values):
        entry.update(values)
        if entry.get('submissionStarted'):
            entry['state']='submitting'
        save()
    ref=entry.get('remoteId')
    if not ref and entry.get('submissionStarted'):
        raise ApiFailure("Gönderim belirsiz. Yeni gönderi engellendi.")
    if platform != "facebook" or account != PAGE_ID:
        raise ApiFailure("Meta hesap kimliği uyuşmuyor.")
    token=env['AYET_FACEBOOK_TOKEN']
    if entry.get('submissionStarted'):
        result=facebook_receipt(token,entry)
    else:
        media=_shared_media(work,job)
        verify_facebook(token)
        result=send_facebook({'facebookToken':token},media,title,
                             caption,entry,persist,due=due)
    if result.get('dueAt') and datetime.fromisoformat(result['dueAt'])!=due:
        raise ApiFailure("Sağlayıcı takvimi farklı.")
    if result.get('status')=='platforma ulaştı' and result.get('url'):
        entry.update(state='published',post=result['id'],url=result['url'],warning=None)
    else:
        entry.update(state='scheduled',post=result['id'],warning=None)
    save()

