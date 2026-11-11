# -*- coding: utf-8 -*-
"""
外部服务适配层：把「真实 API」与「本地确定性实现」收敛成同一组接口。

设计原则（对应 05_管线设计.md §三）：
  1. **live 与 fixture 走同一套下游代码**。下游只认接口，不关心数据从哪来。
  2. **live 缺 key 必须显式报错**，并指名要设哪个环境变量 —— 绝不静默降级。
  3. **fixture 的每个输出必须自带 fixture 标记**（`source` / `is_fixture` 字段），
     下游和报告都能据此把「编造输出」和「真实模型输出」分开。

各服务的环境变量约定：
  | 用途         | 环境变量                          | 服务            |
  |--------------|-----------------------------------|-----------------|
  | 视觉转文字   | GEMINI_API_KEY                    | Gemini 3.1 FL   |
  | 视频生成     | ARK_API_KEY                       | 豆包 Seedance   |
  | 视频生成(备) | KLING_ACCESS_KEY_ID / _SECRET     | 可灵 image2video|
  | 语音合成     | ARK_APP_ID / ARK_ACCESS_TOKEN     | 豆包语音合成    |
  | 视频编码     | FFMPEG_BIN（可选）                | 本地 ffmpeg     |
"""

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

# ---------------------------------------------------------------- 环境事实

#: fixture 模式下所有产出都会带这个标记，下游据此区分「编造」与「真实模型输出」
FIXTURE_TAG = 'FIXTURE'


class LiveKeyMissing(RuntimeError):
    """live 模式缺少必需的环境变量。**不降级，直接抛错。**"""

    def __init__(self, var_names, purpose, extra=''):
        self.var_names = var_names
        self.purpose = purpose
        msg = ('live 模式缺少 API 凭证，无法调用「%s」。\n'
               '  需要设置的环境变量：%s\n'
               '  PowerShell 示例：$env:%s = "<你的 key>"') % (
            purpose, ' / '.join(var_names), var_names[0])
        if extra:
            msg += '\n  ' + extra
        super().__init__(msg)


def need_env(*var_names):
    """取环境变量；任何一个缺失就抛 LiveKeyMissing（带用途说明）。"""
    vals = []
    for v in var_names:
        val = os.environ.get(v, '').strip()
        if not val:
            raise LiveKeyMissing(list(var_names), _PURPOSE.get(var_names[0], var_names[0]))
        vals.append(val)
    return vals[0] if len(vals) == 1 else vals


_PURPOSE = {
    'GEMINI_API_KEY': '视觉转文字（Gemini 3.1 Flash-Lite，读截图抽字段）',
    'ARK_API_KEY': '视频生成（火山方舟豆包 Seedance）',
    'KLING_ACCESS_KEY_ID': '视频生成（可灵 image2video）',
    'KLING_ACCESS_KEY_SECRET': '视频生成（可灵 image2video）',
    'ARK_APP_ID': '语音合成（火山引擎豆包语音合成）',
    'ARK_ACCESS_TOKEN': '语音合成（火山引擎豆包语音合成）',
    'ARK_TTS_CLUSTER': '语音合成（火山引擎豆包语音合成，集群名）',
}


# ---------------------------------------------------------------- 通用工具

def jload(p):
    """读 JSON（统一 UTF-8 + 不转义中文）。"""
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def jdump(obj, p):
    """写 JSON（统一 UTF-8 + 不转义中文 + 缩进 2）。"""
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def http_json(url, payload=None, headers=None, method=None, timeout=120, raw=False):
    """发一个 HTTP 请求；返回解析后的 JSON（或 raw=True 时的 bytes）。"""
    data = None
    hdrs = {'Content-Type': 'application/json', 'User-Agent': 'game2media-studio/1.0'}
    if headers:
        hdrs.update(headers)
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method or ('POST' if data else 'GET'))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8', 'replace')[:600]
        raise RuntimeError('HTTP %s %s → %s' % (e.code, url.split('?')[0], detail))
    except urllib.error.URLError as e:
        raise RuntimeError('网络不可达 %s → %s（live 模式需要外网）' % (url.split('?')[0], e.reason))
    if raw:
        return body
    return json.loads(body.decode('utf-8'))


def sha256_text(s):
    return 'sha256:' + hashlib.sha256(s.encode('utf-8')).hexdigest()[:32]


def b64_image(path):
    with open(path, 'rb') as f:
        return base64.b64encode(f.read()).decode('ascii')


def run_cmd(cmd, timeout=300):
    """跑一个外部命令，返回 (returncode, stdout+stderr)。"""
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                       encoding='utf-8', errors='replace')
    return p.returncode, (p.stdout or '') + (p.stderr or '')


# ---------------------------------------------------------------- ffmpeg 定位

def find_ffmpeg():
    """定位 ffmpeg 可执行文件。

    优先级：FFMPEG_BIN 环境变量 → imageio_ffmpeg 包 → PATH → miniconda 已知路径。
    本机实际情况（2026-11-09 实测）：PATH 的 python 里没有 imageio_ffmpeg，
    但 miniconda3 的 site-packages 里带了一份 7.1 静态构建（含 libx264 / aac / drawtext）。
    """
    env = os.environ.get('FFMPEG_BIN', '').strip()
    if env and os.path.exists(env):
        return env
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.exists(exe):
            return exe
    except Exception:
        pass
    which = shutil.which('ffmpeg')
    if which:
        return which
    # miniconda / conda 常见安装位置
    for base in (r'C:\Users\admin\miniconda3', os.path.expanduser('~') + r'\miniconda3',
                 r'C:\ProgramData\miniconda3'):
        cand = os.path.join(base, 'Lib', 'site-packages', 'imageio_ffmpeg',
                            'binaries', 'ffmpeg-win-x86_64-v7.1.exe')
        if os.path.exists(cand):
            return cand
        cand2 = os.path.join(base, 'Lib', 'site-packages', 'imageio_ffmpeg',
                             'binaries', 'ffmpeg.exe')
        if os.path.exists(cand2):
            return cand2
    raise RuntimeError(
        '找不到 ffmpeg。请设置环境变量 FFMPEG_BIN 指向 ffmpeg 可执行文件，\n'
        '  或安装：pip install imageio-ffmpeg（自带静态构建的 ffmpeg）')


def ffmpeg_version(ffmpeg=None):
    exe = ffmpeg or find_ffmpeg()
    rc, out = run_cmd([exe, '-version'], timeout=30)
    if rc != 0:
        return 'unknown'
    for line in out.splitlines():
        if line.startswith('ffmpeg version'):
            return line.split('ffmpeg version')[1].strip().split(' ')[0]
    return 'unknown'


# ---------------------------------------------------------------- 视觉转文字

#: Gemini 的字段抽取提示词。
#: 设计依据 V6 §五·维度2：让模型对每个字段输出三态判定 V/D/X（不是二态），
#: 并强制带 confidence 与 evidence —— V5 §5.3 已证明「看起来对但错」比缺失更危险。
GEMINI_VISION_PROMPT = """你是一个游戏截图的结构化字段抽取器。图中是《七日·柳驿》的一个游戏界面。

对下列每个字段逐一判定并输出：
1. 从截图里【直接读到的】→ status = "V"，confidence 高（0.9+）
2. 需要【跨帧/结合上下文推断】才能得到的 → status = "D"，confidence 中等（0.5~0.8）
3. 截图里【根本不存在对应信号】→ status = "X"，confidence 说明为 null，并在 uncertain_reason 写明原因

字段清单：
- stage_title    章节标题（如「第一日 · 叩门」）
- stage_prose    叙事正文
- options_label  选项按钮的文字
- options_hint   选项按钮上的代价文案（如「粮 −3　人心 +1」）
- hud_res        侧栏资源数值
- hud_rel        侧栏关系数值
- ending_stats   结局页统计（决策点数/日志条数/不可逆数/生还数）

同时输出：
- scene_description：一句话描述这一帧的画面内容（镜头、氛围、可见元素）
- visible_characters：画面中可见的角色中文名数组，没有就空数组

严格输出 JSON，不要任何解释文字、不要 markdown 代码块。格式：
{"fields": [{"field": "...", "value": "..."|null, "status": "V|D|X",
             "confidence": 0.0, "evidence": "在图中的什么位置看到了这个值",
             "uncertain_reason": null}],
 "scene_description": "...",
 "visible_characters": ["..."]}"""


class GeminiVision:
    """live：Gemini 3.1 Flash-Lite 读 PNG 抽字段。

    模型 ID 默认取 V6 报告的推荐值；可用 GEMINI_MODEL 覆盖。
    注意（2026-11-09 检索）：Google Firebase 文档已把 gemini-3.1-flash-lite 标为旧版，
    建议改用 gemini-3.5-flash-lite，故此处把模型 ID 做成可配置。
    """

    MODEL_DEFAULT = 'gemini-3.1-flash-lite'
    ENDPOINT = 'https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent'

    def __init__(self):
        self.api_key = need_env('GEMINI_API_KEY')
        self.model = os.environ.get('GEMINI_MODEL', self.MODEL_DEFAULT).strip() or self.MODEL_DEFAULT
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def describe(self, image_path):
        payload = {
            'contents': [{'parts': [
                {'inline_data': {'mime_type': 'image/png', 'data': b64_image(image_path)}},
                {'text': GEMINI_VISION_PROMPT},
            ]}],
            'generationConfig': {'temperature': 0.0, 'max_output_tokens': 2048},
        }
        url = self.ENDPOINT % self.model
        resp = http_json(url, payload, headers={'x-goog-api-key': self.api_key})
        self.calls += 1
        usage = resp.get('usageMetadata') or {}
        self.input_tokens += usage.get('promptTokenCount', 0)
        self.output_tokens += usage.get('candidatesTokenCount', 0)
        txt = ''
        for cand in resp.get('candidates', []):
            for part in (cand.get('content') or {}).get('parts', []):
                txt += part.get('text', '')
        txt = txt.strip()
        if txt.startswith('```'):
            txt = txt.split('```')[1]
            if txt.lstrip().startswith('json'):
                txt = txt.lstrip()[4:]
        try:
            data = json.loads(txt)
        except json.JSONDecodeError:
            raise RuntimeError('Gemini 返回的不是合法 JSON：%s' % txt[:400])
        data['_is_fixture'] = False
        data['_model'] = self.model
        data['_provider'] = 'gemini'
        return data

    def cost_note(self):
        """按 V6 §3.1 的单价估算本次调用的成本（USD）。"""
        # Gemini 3.1 Flash-Lite: 输入 $0.25/1M，输出 $1.50/1M
        return (self.input_tokens * 0.25 + self.output_tokens * 1.50) / 1e6


# ---------------------------------------------------------------- 视频生成

class DoubaoVideo:
    """live：火山方舟豆包 Seedance 2.5 文生视频（异步任务 + 轮询）。

    接口格式依据官方文档（2026-11-09 检索）：
      POST /api/v3/contents/generations/tasks  → data.task_id
      GET  /api/v3/contents/generations/tasks/{id} → data.status / data.content.video_url
    """

    MODEL_DEFAULT = 'doubao-seedance-2-5-260628'
    BASE = 'https://ark.cn-beijing.volces.com/api/v3'

    def __init__(self):
        self.api_key = need_env('ARK_API_KEY')
        self.model = os.environ.get('ARK_VIDEO_MODEL', self.MODEL_DEFAULT)
        self.calls = 0

    def generate(self, prompt, ratio='9:16', duration=5, poll_interval=10, max_wait=900):
        payload = {
            'model': self.model,
            'content': [{'type': 'text', 'text': prompt}],
            'generate_audio': False,
            'ratio': ratio,
            'duration': duration,
            'watermark': True,
        }
        r = http_json(self.BASE + '/contents/generations/tasks', payload,
                      headers={'Authorization': 'Bearer ' + self.api_key})
        task_id = (r.get('data') or {}).get('task_id')
        if not task_id:
            raise RuntimeError('Seedance 未返回 task_id：%s' % json.dumps(r, ensure_ascii=False)[:300])
        self.calls += 1
        waited = 0
        while waited < max_wait:
            time.sleep(poll_interval)
            waited += poll_interval
            q = http_json(self.BASE + '/contents/generations/tasks/' + task_id,
                          headers={'Authorization': 'Bearer ' + self.api_key})
            d = q.get('data') or {}
            st = d.get('status')
            if st == 'succeeded':
                url = ((d.get('content') or {}).get('video_url')
                       or (d.get('content') or {}).get('video_url'))
                if not url:
                    raise RuntimeError('Seedance 任务成功但无 video_url：%s' % json.dumps(d, ensure_ascii=False)[:300])
                return url
            if st == 'failed':
                raise RuntimeError('Seedance 任务失败：%s' % json.dumps(d, ensure_ascii=False)[:400])
        raise RuntimeError('Seedance 任务超时（%ds 未完成）' % max_wait)


def kling_jwt(access_key_id, secret_key, expire_seconds=1800):
    """可灵用 HS256 JWT 而非裸 API Key（官方要求）。

    手写实现而不引入 PyJWT —— 少一个依赖，且这段逻辑必须能被审阅。
    """
    import hmac
    now = int(time.time())
    header = {'alg': 'HS256', 'typ': 'JWT'}
    payload = {'iss': access_key_id, 'exp': now + expire_seconds, 'nbf': now - 5}

    def seg(obj):
        return base64.urlsafe_b64encode(json.dumps(obj, separators=(',', ':')).encode()).rstrip(b'=')

    signing = seg(header) + b'.' + seg(payload)
    sig = base64.urlsafe_b64encode(
        hmac.new(secret_key.encode(), signing, hashlib.sha256).digest()).rstrip(b'=')
    return (signing + b'.' + sig).decode()


class KlingVideo:
    """live：可灵 image2video（图生视频）。

    接口格式依据官方文档（2026-11-09 检索）：
      POST /v1/videos/image2video → data.task_id
      GET  /v1/videos/image2video/{id} → data.task_status / data.task_result.videos[0].url
    """

    MODEL_DEFAULT = 'kling-v2-6'
    BASE = 'https://api.klingai.com/v1'

    def __init__(self):
        self.ak, self.sk = need_env('KLING_ACCESS_KEY_ID', 'KLING_ACCESS_KEY_SECRET')
        self.model = os.environ.get('KLING_MODEL', self.MODEL_DEFAULT)
        self.calls = 0

    def _headers(self):
        return {'Authorization': 'Bearer ' + kling_jwt(self.ak, self.sk),
                'Content-Type': 'application/json'}

    def generate(self, prompt, image=None, duration=5, ratio='9:16',
                 negative_prompt=None, poll_interval=15, max_wait=1200):
        payload = {'model_name': self.model, 'prompt': prompt,
                   'duration': str(duration), 'mode': 'std', 'aspect_ratio': ratio}
        if image:
            payload['image'] = image
        if negative_prompt:
            payload['negative_prompt'] = negative_prompt
        r = http_json(self.BASE + '/videos/image2video', payload, headers=self._headers())
        if r.get('code') not in (0, None):
            raise RuntimeError('可灵业务错误 code=%s message=%s' % (r.get('code'), r.get('message')))
        task_id = (r.get('data') or {}).get('task_id')
        if not task_id:
            raise RuntimeError('可灵未返回 task_id：%s' % json.dumps(r, ensure_ascii=False)[:300])
        self.calls += 1
        waited = 0
        while waited < max_wait:
            time.sleep(poll_interval)
            waited += poll_interval
            q = http_json(self.BASE + '/videos/image2video/' + task_id, headers=self._headers())
            d = q.get('data') or {}
            st = d.get('task_status')
            if st == 'succeed':
                vids = (d.get('task_result') or {}).get('videos') or []
                if not vids:
                    raise RuntimeError('可灵任务成功但无视频 URL')
                return vids[0]['url']
            if st == 'failed':
                raise RuntimeError('可灵任务失败：%s' % d.get('task_status_msg'))
        raise RuntimeError('可灵任务超时（%ds 未完成）' % max_wait)


# ---------------------------------------------------------------- 语音合成

class DoubaoTTS:
    """live：火山引擎豆包语音合成（HTTP query 接口，返回 base64 音频）。

    接口格式依据官方文档（2026-11-09 检索）：
      POST https://openspeech.bytedance.com/api/v1/tts
      Authorization: Bearer;{token}
      body: {app:{appid,token,cluster}, user:{uid}, audio:{voice_type,encoding,speed_ratio,emotion},
             request:{reqid,text,operation:'query'}}
      resp: {code:3000, data: "<base64>"}
    """

    URL = 'https://openspeech.bytedance.com/api/v1/tts'
    VOICE_DEFAULT = 'BV001_streaming'

    def __init__(self):
        self.appid = need_env('ARK_APP_ID')
        self.token = need_env('ARK_ACCESS_TOKEN')
        self.cluster = os.environ.get('ARK_TTS_CLUSTER', 'volcano_tts').strip() or 'volcano_tts'
        self.voice = os.environ.get('ARK_TTS_VOICE', self.VOICE_DEFAULT)
        self.calls = 0
        self.chars = 0

    def synthesize(self, text, emotion=None, emotion_scale=4, speed_ratio=1.0, out_path=None):
        audio = {'voice_type': self.voice, 'encoding': 'mp3',
                 'speed_ratio': speed_ratio, 'rate': 24000}
        if emotion:
            audio['emotion'] = emotion
            audio['emotion_scale'] = emotion_scale
        payload = {
            'app': {'appid': self.appid, 'token': self.token, 'cluster': self.cluster},
            'user': {'uid': 'game2media-studio'},
            'audio': audio,
            'request': {'reqid': hashlib.md5(('%s|%s' % (text, time.time())).encode()).hexdigest(),
                        'text': text, 'text_type': 'plain', 'operation': 'query'},
        }
        r = http_json(self.URL, payload,
                      headers={'Authorization': 'Bearer;' + self.token})
        if r.get('code') != 3000:
            raise RuntimeError('豆包 TTS 失败 code=%s message=%s' % (r.get('code'), r.get('message')))
        blob = base64.b64decode(r['data'])
        self.calls += 1
        self.chars += len(text)
        if out_path:
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            with open(out_path, 'wb') as f:
                f.write(blob)
        return blob


# ---------------------------------------------------------------- 本地确定性实现（fixture）

class FixtureVision:
    """fixture：视觉转文字的本地确定性实现。

    **这不是模型输出。** 它做的是：
      1. 用 V5 已有字段矩阵（field_matrix.py）的 RULES 规则表，对「屏幕上有什么」
         逐字段判定 V / D / X；
      2. 字段的值来自【同一帧的 DOM 抽取】（frames.json 里已存好），
         也就是说值是真实的、可核对的，只有「判定」这一步是规则表而非模型。

    这样做的理由：V5 §5.1 已证明召回率的天花板由 UI 密度决定，不由模型决定。
    fixture 模式的价值是**跑通机械链路**（schema、追溯、断言、合成），
    不是证明「模型能读出多少」——那是 live 模式 + V6 §六 Step 2/3 的事。
    """

    def __init__(self, rules, field_labels):
        self.rules = rules              # field -> (visible_set, derivable_set, desc)
        self.field_labels = field_labels
        self.calls = 0

    def describe(self, frame):
        """frame: capture_shots.js 产出的帧记录（含 stage_text / options / hud_*）。"""
        self.calls += 1
        # 屏幕上真实存在的信号源（严格版：剔除右栏遥测流）
        active = set()
        if frame.get('day_label'):
            active.add('stage_title')
        if frame.get('stage_text'):
            active.add('stage_prose')
        if frame.get('options'):
            active.add('options_label')
            active.add('options_hint')
        if frame.get('hud_res'):
            active.add('hud_res')
        if frame.get('hud_rel'):
            active.add('hud_rel')
        if frame.get('phase') == 'ending':
            active.add('ending_stats')

        values = {
            'stage_title': (frame.get('day_label') or '') + ' · ' +
                           ((frame.get('stage_text') or '').split('\n')[0] if frame.get('stage_text') else ''),
            'stage_prose': frame.get('stage_text') or '',
            'options_label': ' | '.join(o['label'] for o in frame.get('options', [])) or None,
            'options_hint': ' | '.join(o['hint'] for o in frame.get('options', [])) if frame.get('options') else None,
            'hud_res': frame.get('hud_res') or None,
            'hud_rel': frame.get('hud_rel') or None,
            'ending_stats': None,
        }
        if frame.get('phase') == 'ending':
            txt = frame.get('stage_text') or ''
            nums = [x for x in txt.split('\n') if x.strip()]
            values['ending_stats'] = ' / '.join(nums[3:8]) if len(nums) >= 8 else txt

        fields = []
        for name in ('stage_title', 'stage_prose', 'options_label', 'options_hint',
                     'hud_res', 'hud_rel', 'ending_stats'):
            val = values.get(name)
            visible, derivable, desc = self.rules.get(name, (set(), set(), ''))
            if val:
                status, conf, evid = 'V', 0.95, 'DOM 直读：%s' % self.field_labels.get(name, name)
            elif derivable and derivable <= active:
                status, conf, evid = 'D', 0.65, '需跨帧推断：%s' % desc
            else:
                status, conf, evid = 'X', None, None
            fields.append({
                'field': name, 'value': val, 'status': status, 'confidence': conf,
                'evidence': evid,
                'uncertain_reason': ('该信号在当前帧的屏幕上不存在' if status == 'X' else None),
            })
        return {
            'fields': fields,
            'scene_description': self._describe(frame),
            'visible_characters': self._chars(frame),
            '_is_fixture': True,
            '_fixture_note': '字段值来自同帧 DOM 直读（真实数据）；V/D/X 判定来自 V5 字段矩阵规则表，非模型输出',
            '_provider': 'fixture:field_matrix',
            '_model': None,
        }

    @staticmethod
    def _describe(frame):
        phase = frame.get('phase')
        title = (frame.get('day_label') or '').strip()
        if phase == 'choice':
            n = len(frame.get('options', []))
            return '%s 决策页：右侧三个选项按钮可见，侧栏显示资源与三人关系数值。' % (title or '当前日')
        if phase == 'result':
            return '%s 结果页：叙事正文区显示本夜的结果叙述与角色台词。' % (title or '当前日')
        return '终局页：显示结局标题、四项统计（决策点/日志条数/不可逆事件/生还）与三个操作按钮。'

    @staticmethod
    def _chars(frame):
        txt = (frame.get('stage_text') or '')
        names = []
        for cid, nm in (('hanqi', '韩七'), ('liuniang', '柳娘'), ('ashi', '阿石')):
            if nm in txt:
                names.append(nm)
        return names


class FixtureVideo:
    """fixture：视频生成。

    **不生成任何画面。** 它返回 None，上层必须改用「真实抓帧」当画面素材。
    这是刻意的：假视频比没视频更糟 —— 它会让下游的帧检、字幕对齐、
    一致性回归全部失去意义（V5 §5.3 的教训在视频侧的翻版）。
    """

    def generate(self, *a, **kw):
        return None


class FixtureTTS:
    """fixture：语音合成。

    用 edge-tts（本地调用微软 Edge 朗读端点）真实合成出 MP3 —— 音频是**真的**，
    不是占位符，但**没有商用授权**（微软未公开授予 Edge Read Aloud 音频再分发权）。
    因此 fixture 产物的音频只能内部试听/质检，不能出商单。产物里会写明这一点。
    """

    def __init__(self, voice='zh-CN-YunxiNeural'):
        self.voice = voice
        self.calls = 0
        self.chars = 0
        self._available = None

    def available(self):
        if self._available is None:
            try:
                import edge_tts  # noqa: F401
                self._available = True
            except Exception:
                self._available = False
        return self._available

    def synthesize(self, text, emotion=None, emotion_scale=4, speed_ratio=1.0, out_path=None):
        if not self.available():
            raise RuntimeError(
                'fixture 模式需要 edge-tts 才能合成语音，但未安装。\n'
                '  安装：pip install --index-url https://pypi.org/simple edge-tts\n'
                '  注意：本机 pip 清华镜像当前对该包返回 "from versions: none"，需换源。')
        import asyncio
        import edge_tts
        rate_pct = int(round((speed_ratio - 1.0) * 100))

        async def _go():
            comm = edge_tts.Communicate(text, self.voice, rate='+%d%%' % rate_pct)
            await comm.save(out_path)

        asyncio.run(_go())
        self.calls += 1
        self.chars += len(text)
        return out_path


# ---------------------------------------------------------------- 汇总

def build(mode, **kw):
    """按模式装配全套 provider。

    fixture 模式返回的每个对象都带 is_fixture 标记（由各自 provider 的输出体现）。
    """
    if mode == 'live':
        return {
            'vision': GeminiVision(),
            'video': DoubaoVideo(),
            'video_alt': KlingVideo(),
            'tts': DoubaoTTS(),
            'mode': 'live',
        }
    return {
        'vision': FixtureVision(kw['rules'], kw['field_labels']),
        'video': FixtureVideo(),
        'video_alt': FixtureVideo(),
        'tts': FixtureTTS(kw.get('tts_voice', 'zh-CN-YunxiNeural')),
        'mode': 'fixture',
    }
