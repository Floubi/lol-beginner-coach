# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None
here = os.path.abspath(SPECPATH)

a = Analysis(
    ['app.py'],
    pathex=[here],
    binaries=[],
    datas=[
        ('theme.qss', '.'),
        ('models', 'models'),
        ('fixtures', 'fixtures'),
        ('builds', 'builds'),
        ('champion_threats.json', '.'),
        ('data', 'data'),          # hud 글자본(digits.npz) 등. hud/*.py 가 ../data 로 찾는다
    ],
    hiddenimports=[
        'widgets',
        'widgets.main_window',
        'widgets.titlebar',
        'widgets.offline_panel',
        'widgets.champselect_panel',
        'widgets.ingame_panel',
        'widgets.decide_paint',
        'widgets.plan_paint',
        'decide',
        'plan',
        'widgets.settings_panel',
        'widgets.common',
        'widgets.hud_overlay',     # 게임 화면 곳곳 표시 층(app.py 가 함수 안에서 늦게 부름)
        'hudlayer',
        'viewmodel',
        'buildlogic',
        'champselect',
        'champselect_screen',
        'constants',
        'ddragon',
        'hudfuse',
        'jamo',
        'lcuwrite',
        'liveclient',
        'paddleocr_rec',
        'screenfeed',
        'wrapko',
    ] + collect_submodules('hud'),   # 화면 읽기(쿨다운·미니맵). 안쪽에서 늦게 불러서 꼭 적어야 한다
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'scipy', 'PIL', 'onnxruntime'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='lol-coach',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='lol-coach',
)
