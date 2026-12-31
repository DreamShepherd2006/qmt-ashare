#encoding:gbk
# =====================================================================
# 探针 A · QMT 本地数据对「已到期合约」的处理（只读，不下单，不写文件）
#
# 背景：202612 合约 2026-12-23 到期，之后 get_option_list 可能拿不到它们。
#      本探针回答：把合约代码直接写死（绕过 get_option_list），
#      本地 1m 数据 / 合约规格还能不能读？到期日之后还有没有数据？
#
# 跑法：QMT -> 模型研究 -> 新建 Python 策略 -> 粘贴 probe_expired_v1.gbk.py
#      主图任意标的 / 任意周期，回测区间随意（after_init 立即跑；
#      after_init 没触发时第一根 handlebar 补跑）。
# 输出全部以 [EXPA] 开头，约 20 行，跑完贴回即可。
# =====================================================================
import time

BUILD = "20261231-1500"
TAG = "[EXPA]"

START = "20260101"
END = "20261231"
POST_START = "20261224"
EXP_DAY = "20261223"

CODES = [
    ("90008459.SZO", "159915 202612 C 2.25 (已到期)"),
    ("90008461.SZO", "159915 202612 P 2.25 (已到期)"),
    ("10011515.SHO", "588000 202612 C 1.30 (已到期)"),
    ("10011516.SHO", "588000 202612 P 1.30 (已到期)"),
    ("90008589.SZO", "159915 202701 C 2.00 (在售对照)"),
]

_done = []


def _p(msg):
    try:
        print(TAG + " " + str(msg))
    except BaseException:
        pass


def _digits(s):
    out = []
    for ch in str(s):
        if ch.isdigit():
            out.append(ch)
    return "".join(out)


def _t14(v):
    d = _digits(v)
    if len(d) >= 14:
        return d[:14]
    if len(d) == 12:
        return d + "00"
    if len(d) == 10:
        return d + "0000"
    if len(d) == 8:
        return d + "000000"
    return str(v)


def _call(C, code, start, end):
    """8 个位置参数（与导出脚本 / opt_bars_probe 验过的写法一致）；返回 (df, err)"""
    try:
        got = C.get_market_data_ex([], [code], "1m", start, end, -1, "none", False)
    except BaseException as e:
        return None, "%s:%s" % (type(e).__name__, str(e)[:60])
    if not isinstance(got, dict):
        return None, "ret_" + type(got).__name__
    df = got.get(code)
    if df is None:
        ks = [str(k) for k in list(got.keys())[:2]]
        return None, "miss(keys=%s)" % (",".join(ks) if ks else "-")
    return df, ""


def _stats(df):
    try:
        idx = list(df.index)
    except BaseException:
        return None
    ts = [_t14(x) for x in idx]
    n = len(ts)
    if n == 0:
        return {"n": 0, "first": "-", "last": "-", "days": 0, "on_exp": 0, "after": 0}
    days = {}
    on_exp = 0
    after = 0
    for t in ts:
        dd = t[:8]
        days[dd] = 1
        if dd == EXP_DAY:
            on_exp += 1
        if dd > EXP_DAY:
            after += 1
    return {"n": n, "first": ts[0], "last": ts[-1], "days": len(days),
            "on_exp": on_exp, "after": after}


def _olist_count(C, undl, month, right, flag):
    try:
        r = C.get_option_list(undl, month, right, flag)
        return len(r or [])
    except BaseException:
        return -1


def _xt_native(c0):
    try:
        from xtquant import xtdata
        got = xtdata.get_market_data_ex([], [c0], period="1m", start_time=START,
                                        end_time=END, count=-1,
                                        dividend_type="none", fill_data=False)
        df = got.get(c0) if isinstance(got, dict) else None
        if df is None:
            return "XT native %s miss keys=%s" % (
                c0, list(got.keys())[:2] if isinstance(got, dict) else "?")
        st = _stats(df)
        return "XT native %s n=%s first=%s last=%s" % (
            c0, st["n"] if st else "?", st["first"] if st else "?",
            st["last"] if st else "?")
    except BaseException as e:
        return "XT native EXC %s:%s" % (type(e).__name__, str(e)[:50])


def _run(C, where):
    try:
        bt = bool(getattr(C, "do_back_test", False))
    except BaseException:
        bt = "?"
    _p("START build=%s where=%s bt=%r" % (BUILD, where, bt))

    # 1) 列表接口：已到期月份还列得出来吗（isavailable True/False 都试）+ 在售对照
    for undl in ("159915.SZ", "588000.SH"):
        parts = []
        for right in ("CALL", "PUT"):
            for flag in (True, False):
                parts.append("%s_%s=%d" % (right[0], "T" if flag else "F",
                                           _olist_count(C, undl, "202612", right, flag)))
        _p("LIST %s 202612 %s" % (undl, " ".join(parts)))
    _p("LIST ctrl 159915.SZ 202701 CALL_T=%d" %
       _olist_count(C, "159915.SZ", "202701", "CALL", True))

    # 2) 每个代码：规格 + 1m 全区间（含到期日根数 / 到期后根数）
    for code, note in CODES:
        det = None
        derr = ""
        try:
            det = C.get_option_detail_data(code)
        except BaseException as e:
            derr = "%s:%s" % (type(e).__name__, str(e)[:40])
        if isinstance(det, dict) and det:
            s = "exp=%s K=%s mult=%s type=%s" % (
                str(det.get("ExpireDate", ""))[:8],
                det.get("OptExercisePrice", ""),
                det.get("VolumeMultiple", ""),
                det.get("OptType", ""))
        elif det is None:
            s = "NONE" + ((" " + derr) if derr else "")
        else:
            s = "EMPTY"
        _p("DETAIL %s %s | %s" % (code, s, note))

        df, err = _call(C, code, START, END)
        if df is None:
            _p("1m %s ERR=%s" % (code, err))
        else:
            st = _stats(df)
            if st is None:
                _p("1m %s NOIDX shape=%s" % (code, str(getattr(df, "shape", ""))))
            else:
                _p("1m %s n=%d first=%s last=%s days=%d on_%s=%d after=%d" % (
                    code, st["n"], st["first"], st["last"], st["days"],
                    EXP_DAY, st["on_exp"], st["after"]))

    # 3) 附加：到期后区间显式查询 / 无后缀代码 / 无时间边界 / tick / 原生 xtdata
    c0 = CODES[0][0]
    df2, err2 = _call(C, c0, POST_START, END)
    if df2 is None:
        _p("POST %s(%s~%s) ERR=%s" % (c0, POST_START, END, err2))
    else:
        st2 = _stats(df2)
        _p("POST %s(%s~%s) n=%s" % (c0, POST_START, END,
                                     st2["n"] if st2 else "NOIDX"))

    bare = c0.split(".")[0]
    df3, err3 = _call(C, bare, START, END)
    if df3 is None:
        _p("BARE %s ERR=%s" % (bare, err3))
    else:
        st3 = _stats(df3)
        _p("BARE %s n=%s last=%s (无后缀)" % (bare, st3["n"] if st3 else "?",
                                            st3["last"] if st3 else "?"))

    try:
        got = C.get_market_data_ex([], [c0], "1m", "", "", -1, "none", False)
        df4 = got.get(c0) if isinstance(got, dict) else None
        if df4 is None:
            _p("NOBOUND %s miss" % c0)
        else:
            st4 = _stats(df4)
            _p("NOBOUND %s n=%s first=%s last=%s" % (
                c0, st4["n"] if st4 else "?", st4["first"] if st4 else "?",
                st4["last"] if st4 else "?"))
    except BaseException as e:
        _p("NOBOUND EXC %s:%s" % (type(e).__name__, str(e)[:60]))

    for code in (c0, CODES[-1][0]):
        try:
            fn = globals().get("get_full_tick")
            t = fn([code]) if fn else C.get_full_tick([code])
            v = t.get(code) if isinstance(t, dict) else None
            if isinstance(v, dict):
                _p("TICK %s last=%s keys=%d" % (code, v.get("lastPrice", None), len(v)))
            else:
                _p("TICK %s EMPTY" % code)
        except BaseException as e:
            _p("TICK %s EXC %s:%s" % (code, type(e).__name__, str(e)[:40]))

    _p(_xt_native(c0))
    _p("END")


def _probe(C, where):
    if _done:
        return
    try:
        _run(C, where)
        _done.append(1)
    except BaseException as e:
        _p("EXC %s:%s" % (type(e).__name__, str(e)[:120]))


def _bar_str(C):
    try:
        tt = C.get_bar_timetag(C.barpos)
        return time.strftime("%Y%m%d%H%M%S", time.localtime(tt / 1000.0))
    except BaseException:
        return "?"


def init(C):
    pass


def after_init(C):
    _probe(C, "after_init")


def handlebar(C):
    _probe(C, "handlebar@" + _bar_str(C))
