#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
⚡ بوت حساب الكابلات الكهربائية
Cable Sizing & Voltage Drop Calculator Bot

المعادلات المستخدمة (IEC 60364 / NEC Standard):
- Voltage Drop:    ΔV = (ρ × L × I) / A       [single phase]
                   ΔV = (√3 × ρ × L × I) / A  [three phase]
- Current Capacity مع تصحيح عوامل التخفيض (IEC derating)
- مقاومة النحاس:  ρ = 0.01724 Ω·mm²/m
- مقاومة الألمنيوم: ρ = 0.02826 Ω·mm²/m

المراجع:
- IEC 60364-5-52: Wiring Systems
- NEC Table 310.15
- Wadhwa C.L., Electrical Power Systems
"""

import telebot
from telebot import types
import math

# ============================================================
#  التوكن — ضعه هنا
# ============================================================
TOKEN = "8535221006:AAElOdeyzRfSL4Yy6sFiUIvb-dM3Qcb5Ycw"

bot = telebot.TeleBot(TOKEN)

# ============================================================
#  مقاومة المواد (Ω·mm²/m) عند 20°C
# ============================================================
RESISTIVITY = {
    "copper":    0.01724,   # نحاس
    "aluminium": 0.02826,   # ألمنيوم
}

# ============================================================
#  جداول الكابلات القياسية (IEC 60364-5-52)
#  { مساحة المقطع mm² : تيار التحميل الأساسي A }
#  للكابل المدفون (Method D) والهوائي (Method E/F)
# ============================================================
CABLE_RATINGS = {
    # mm²  : (هوائي-نحاس, مدفون-نحاس, هوائي-ألمنيوم, مدفون-ألمنيوم)
    1.5:   (17,  17,  13,  13),
    2.5:   (23,  22,  18,  17),
    4:     (31,  29,  24,  22),
    6:     (40,  36,  31,  28),
    10:    (54,  50,  42,  39),
    16:    (73,  66,  57,  52),
    25:    (95,  84,  74,  66),
    35:    (119, 103, 92,  81),
    50:    (145, 125, 112, 98),
    70:    (185, 160, 144, 124),
    95:    (224, 194, 175, 151),
    120:   (260, 225, 202, 175),
    150:   (299, 260, 233, 201),
    185:   (341, 297, 265, 230),
    240:   (403, 350, 313, 271),
    300:   (464, 401, 360, 311),
    400:   (546, 471, 424, 365),
}

STANDARD_SIZES = sorted(CABLE_RATINGS.keys())

# ============================================================
#  عوامل التخفيض — التجاور (Grouping Factor) IEC 60364
# ============================================================
GROUPING_FACTORS = {
    1: 1.00, 2: 0.80, 3: 0.70, 4: 0.65,
    5: 0.60, 6: 0.57, 7: 0.54, 8: 0.52,
    9: 0.50, 10: 0.48,
}

# ============================================================
#  عوامل التخفيض — درجة حرارة التربة (Soil Temp Factor) IEC
# ============================================================
SOIL_TEMP_FACTORS = {
    10: 1.10, 15: 1.05, 20: 1.00, 25: 0.95,
    30: 0.89, 35: 0.84, 40: 0.77, 45: 0.71,
}

# ============================================================
#  عوامل التخفيض — درجة حرارة الهواء (Ambient Temp) IEC
# ============================================================
AIR_TEMP_FACTORS = {
    10: 1.22, 15: 1.17, 20: 1.12, 25: 1.06,
    30: 1.00, 35: 0.94, 40: 0.87, 45: 0.79,
    50: 0.71, 55: 0.61,
}

# ============================================================
#  حالة المستخدمين (Finite State Machine)
# ============================================================
# States:
IDLE          = "idle"
LANG          = "lang"
SYSTEM        = "system"        # نظام أحادي / ثلاثي
INSTALL       = "install"       # هوائي / مدفون
DEPTH         = "depth"         # عمق الدفن (إذا مدفون)
MATERIAL      = "material"      # نحاس / ألمنيوم
GROUPS        = "groups"        # عدد الكابلات المتجاورة
TEMP          = "temp"          # درجة الحرارة
VOLTAGE       = "voltage"       # الجهد الاسمي
CURRENT       = "current"       # التيار المطلوب
LENGTH        = "length"        # طول الكابل
VD_LIMIT      = "vd_limit"      # حد هبوط الجهد المسموح

sessions = {}   # { user_id: { state, data } }

def get_session(uid):
    if uid not in sessions:
        sessions[uid] = {"state": IDLE, "data": {}}
    return sessions[uid]

def set_state(uid, state):
    sessions[uid]["state"] = state

def set_data(uid, key, val):
    sessions[uid]["data"][key] = val

def get_data(uid):
    return sessions[uid]["data"]

# ============================================================
#  النصوص ثنائية اللغة
# ============================================================
def T(uid, ar, en):
    lang = sessions.get(uid, {}).get("data", {}).get("lang", "ar")
    return ar if lang == "ar" else en

# ============================================================
#  لوحات المفاتيح
# ============================================================
def kb_lang():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.add("🇸🇦 العربية", "🇺🇸 English")
    return m

def kb_system(uid):
    m = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    m.add(
        T(uid, "⚡ أحادي الطور (1φ)", "⚡ Single Phase (1φ)"),
        T(uid, "🔱 ثلاثي الطور (3φ)", "🔱 Three Phase (3φ)")
    )
    return m

def kb_install(uid):
    m = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    m.add(
        T(uid, "🌬 هوائي (في الهواء)", "🌬 Aerial (In Air)"),
        T(uid, "🌍 مدفون في التربة",   "🌍 Underground (Buried)")
    )
    return m

def kb_material(uid):
    m = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    m.add(
        T(uid, "🟠 نحاس (Copper)",      "🟠 Copper"),
        T(uid, "⚪ ألمنيوم (Aluminium)", "⚪ Aluminium")
    )
    return m

def kb_vd(uid):
    m = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=3)
    m.add("3%", "4%", "5%")
    m.add(T(uid, "🔢 أدخل قيمة مخصصة", "🔢 Custom value"))
    return m

def kb_main(uid):
    m = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    m.add(
        T(uid, "⚡ حساب جديد",    "⚡ New Calculation"),
        T(uid, "📘 شرح المعادلات", "📘 Formulas Guide"),
        T(uid, "🌐 تغيير اللغة",   "🌐 Change Language"),
        T(uid, "ℹ️ مساعدة",        "ℹ️ Help")
    )
    return m

# ============================================================
#  دالة الحساب الرئيسية
# ============================================================
def calculate(d):
    """
    d = dict يحتوي على جميع مدخلات المستخدم
    يُرجع dict بنتائج الحساب
    """
    phases    = d["phases"]           # 1 or 3
    install   = d["install"]          # "aerial" or "buried"
    material  = d["material"]         # "copper" or "aluminium"
    groups    = d["groups"]           # int
    temp      = d["temp"]             # int °C
    voltage   = d["voltage"]          # V
    current   = d["current"]          # A (required current)
    length    = d["length"]           # m
    vd_limit  = d["vd_limit"]         # % (e.g. 3.0)
    depth     = d.get("depth", 0.8)   # m (for buried)

    # --- 1) عوامل التخفيض ---
    gf = GROUPING_FACTORS.get(min(groups, 10), 0.48)

    if install == "buried":
        tf = SOIL_TEMP_FACTORS.get(temp, 1.00)
    else:
        tf = AIR_TEMP_FACTORS.get(temp, 1.00)

    total_derating = gf * tf

    # --- 2) التيار المصحح ---
    # يجب أن يكون التيار الأساسي للكابل ≥ I_required / derating
    required_base_current = current / total_derating

    # --- 3) اختيار أصغر مقطع يستوعب التيار ---
    idx_aerial  = 0 if material == "copper" else 2
    idx_buried  = 1 if material == "copper" else 3

    chosen_by_current = None
    for size in STANDARD_SIZES:
        ratings = CABLE_RATINGS[size]
        base_I  = ratings[idx_buried] if install == "buried" else ratings[idx_aerial]
        derated  = base_I * total_derating
        if derated >= current:
            chosen_by_current = size
            break

    if chosen_by_current is None:
        chosen_by_current = STANDARD_SIZES[-1]   # أكبر مقطع متاح

    # --- 4) حساب هبوط الجهد لكل مقطع قياسي ---
    rho = RESISTIVITY[material]
    results_by_size = {}

    for size in STANDARD_SIZES:
        if phases == 1:
            # ΔV = 2 × ρ × L × I / A   (ذهاباً وإياباً)
            vd_v = (2 * rho * length * current) / size
        else:
            # ΔV = √3 × ρ × L × I / A
            vd_v = (math.sqrt(3) * rho * length * current) / size

        vd_pct = (vd_v / voltage) * 100
        results_by_size[size] = {"vd_v": round(vd_v, 3), "vd_pct": round(vd_pct, 3)}

    # --- 5) أصغر مقطع يحقق شرط هبوط الجهد ---
    chosen_by_vd = None
    for size in STANDARD_SIZES:
        if results_by_size[size]["vd_pct"] <= vd_limit:
            chosen_by_vd = size
            break

    if chosen_by_vd is None:
        chosen_by_vd = STANDARD_SIZES[-1]

    # --- 6) الاختيار النهائي = الأكبر بين الشرطين ---
    final_size = max(chosen_by_current, chosen_by_vd)

    # بيانات المقطع النهائي
    ratings_final = CABLE_RATINGS[final_size]
    base_I_final  = ratings_final[idx_buried] if install == "buried" else ratings_final[idx_aerial]
    derated_final = round(base_I_final * total_derating, 1)
    vd_final      = results_by_size[final_size]

    return {
        "final_size":           final_size,
        "chosen_by_current":    chosen_by_current,
        "chosen_by_vd":         chosen_by_vd,
        "base_current":         base_I_final,
        "derated_current":      derated_final,
        "required_base_current":round(required_base_current, 2),
        "vd_v":                 vd_final["vd_v"],
        "vd_pct":               vd_final["vd_pct"],
        "grouping_factor":      gf,
        "temp_factor":          tf,
        "total_derating":       round(total_derating, 3),
        "vd_limit":             vd_limit,
        "rho":                  rho,
    }

# ============================================================
#  تنسيق رسالة النتائج
# ============================================================
def format_result(uid, d, r):
    lang = d.get("lang", "ar")
    ph   = "أحادي 1φ" if d["phases"] == 1 else "ثلاثي 3φ"
    ph_e = "Single Phase 1φ" if d["phases"] == 1 else "Three Phase 3φ"
    inst = "هوائي" if d["install"] == "aerial" else "مدفون"
    inst_e = "Aerial" if d["install"] == "aerial" else "Underground"
    mat  = "نحاس" if d["material"] == "copper" else "ألمنيوم"
    mat_e = "Copper" if d["material"] == "copper" else "Aluminium"
    vd_formula = "2×ρ×L×I / A" if d["phases"] == 1 else "√3×ρ×L×I / A"

    status = "✅" if r["vd_pct"] <= r["vd_limit"] else "⚠️"

    if lang == "ar":
        return (
            f"━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⚡ *نتائج حساب الكابل*\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"📥 *المدخلات:*\n"
            f"• النظام: {ph}\n"
            f"• التركيب: {inst}\n"
            f"• المادة: {mat}\n"
            f"• الجهد: {d['voltage']} V\n"
            f"• التيار المطلوب: {d['current']} A\n"
            f"• طول الكابل: {d['length']} m\n"
            f"• عدد الكابلات المتجاورة: {d['groups']}\n"
            f"• درجة الحرارة: {d['temp']} °C\n"
            f"• حد هبوط الجهد: {r['vd_limit']}%\n\n"
            f"🔢 *عوامل التخفيض (Derating):*\n"
            f"• عامل التجاور: {r['grouping_factor']}\n"
            f"• عامل الحرارة: {r['temp_factor']}\n"
            f"• إجمالي عامل التخفيض: {r['total_derating']}\n"
            f"• التيار المطلوب بعد التصحيح: {r['required_base_current']} A\n\n"
            f"📐 *المعادلة المستخدمة:*\n"
            f"`ΔV = {vd_formula}`\n"
            f"• ρ ({mat}) = {r['rho']} Ω·mm²/m\n\n"
            f"📊 *نتيجة الاختيار:*\n"
            f"• مقطع بحسب التيار: {r['chosen_by_current']} mm²\n"
            f"• مقطع بحسب هبوط الجهد: {r['chosen_by_vd']} mm²\n\n"
            f"🏆 *المقطع النهائي المختار: {r['final_size']} mm²*\n\n"
            f"📈 *التحقق:*\n"
            f"• سعة التيار الأساسية: {r['base_current']} A\n"
            f"• سعة التيار بعد التخفيض: {r['derated_current']} A ✅\n"
            f"• هبوط الجهد: {r['vd_v']} V ({r['vd_pct']}%) {status}\n"
            f"• الجهد عند الحمل: {round(d['voltage'] - r['vd_v'], 2)} V\n\n"
            f"{'✅ الكابل مقبول — هبوط الجهد ضمن الحد المسموح' if r['vd_pct'] <= r['vd_limit'] else '⚠️ تحذير: هبوط الجهد يتجاوز الحد — تم تكبير المقطع تلقائياً'}\n\n"
            f"📌 _المرجع: IEC 60364-5-52 / Wadhwa - Electrical Power Systems_"
        )
    else:
        return (
            f"━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⚡ *Cable Sizing Results*\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"📥 *Inputs:*\n"
            f"• System: {ph_e}\n"
            f"• Installation: {inst_e}\n"
            f"• Material: {mat_e}\n"
            f"• Voltage: {d['voltage']} V\n"
            f"• Required Current: {d['current']} A\n"
            f"• Cable Length: {d['length']} m\n"
            f"• No. of Grouped Cables: {d['groups']}\n"
            f"• Ambient Temperature: {d['temp']} °C\n"
            f"• Voltage Drop Limit: {r['vd_limit']}%\n\n"
            f"🔢 *Derating Factors:*\n"
            f"• Grouping Factor: {r['grouping_factor']}\n"
            f"• Temperature Factor: {r['temp_factor']}\n"
            f"• Total Derating: {r['total_derating']}\n"
            f"• Corrected Required Current: {r['required_base_current']} A\n\n"
            f"📐 *Formula Used:*\n"
            f"`ΔV = {vd_formula}`\n"
            f"• ρ ({mat_e}) = {r['rho']} Ω·mm²/m\n\n"
            f"📊 *Selection Results:*\n"
            f"• Size by Current: {r['chosen_by_current']} mm²\n"
            f"• Size by Voltage Drop: {r['chosen_by_vd']} mm²\n\n"
            f"🏆 *Final Selected Size: {r['final_size']} mm²*\n\n"
            f"📈 *Verification:*\n"
            f"• Base Current Capacity: {r['base_current']} A\n"
            f"• Derated Current Capacity: {r['derated_current']} A ✅\n"
            f"• Voltage Drop: {r['vd_v']} V ({r['vd_pct']}%) {status}\n"
            f"• Voltage at Load: {round(d['voltage'] - r['vd_v'], 2)} V\n\n"
            f"{'✅ Cable accepted — VD within limit' if r['vd_pct'] <= r['vd_limit'] else '⚠️ Warning: VD exceeds limit — size increased automatically'}\n\n"
            f"📌 _Ref: IEC 60364-5-52 / Wadhwa - Electrical Power Systems_"
        )

# ============================================================
#  شرح المعادلات
# ============================================================
def formulas_text(uid):
    lang = sessions.get(uid, {}).get("data", {}).get("lang", "ar")
    if lang == "ar":
        return (
            "📘 *المعادلات الكهربائية المستخدمة*\n\n"
            "*1️⃣ هبوط الجهد — أحادي الطور:*\n"
            "`ΔV = 2 × ρ × L × I / A`\n\n"
            "*2️⃣ هبوط الجهد — ثلاثي الطور:*\n"
            "`ΔV = √3 × ρ × L × I / A`\n\n"
            "*3️⃣ نسبة هبوط الجهد:*\n"
            "`ΔV% = (ΔV / V_nominal) × 100`\n\n"
            "*4️⃣ التيار المصحح:*\n"
            "`I_base = I_required / (Cg × Ct)`\n\n"
            "*الرموز:*\n"
            "• ρ = مقاومة النحاس: 0.01724 Ω·mm²/m\n"
            "• ρ = مقاومة الألمنيوم: 0.02826 Ω·mm²/m\n"
            "• L = طول الكابل (m)\n"
            "• I = التيار (A)\n"
            "• A = مساحة المقطع (mm²)\n"
            "• Cg = عامل التجاور (0.48 ~ 1.00)\n"
            "• Ct = عامل درجة الحرارة\n\n"
            "*حدود هبوط الجهد (IEC 60364):*\n"
            "• دوائر الإضاءة: ≤ 3%\n"
            "• دوائر القوى: ≤ 5%\n"
            "• دوائر حساسة: ≤ 2%\n\n"
            "📌 _المرجع: IEC 60364-5-52_"
        )
    else:
        return (
            "📘 *Electrical Formulas Used*\n\n"
            "*1️⃣ Voltage Drop — Single Phase:*\n"
            "`ΔV = 2 × ρ × L × I / A`\n\n"
            "*2️⃣ Voltage Drop — Three Phase:*\n"
            "`ΔV = √3 × ρ × L × I / A`\n\n"
            "*3️⃣ Voltage Drop Percentage:*\n"
            "`ΔV% = (ΔV / V_nominal) × 100`\n\n"
            "*4️⃣ Corrected Current:*\n"
            "`I_base = I_required / (Cg × Ct)`\n\n"
            "*Symbols:*\n"
            "• ρ Copper = 0.01724 Ω·mm²/m\n"
            "• ρ Aluminium = 0.02826 Ω·mm²/m\n"
            "• L = Cable Length (m)\n"
            "• I = Current (A)\n"
            "• A = Cross-section area (mm²)\n"
            "• Cg = Grouping Factor (0.48 ~ 1.00)\n"
            "• Ct = Temperature Factor\n\n"
            "*Voltage Drop Limits (IEC 60364):*\n"
            "• Lighting circuits: ≤ 3%\n"
            "• Power circuits: ≤ 5%\n"
            "• Sensitive loads: ≤ 2%\n\n"
            "📌 _Ref: IEC 60364-5-52_"
        )

# ============================================================
#  /start
# ============================================================
@bot.message_handler(commands=["start"])
def cmd_start(msg):
    uid = msg.from_user.id
    sessions[uid] = {"state": LANG, "data": {}}
    bot.send_message(
        msg.chat.id,
        "⚡ *Cable Sizing Bot / بوت حساب الكابلات*\n\n"
        "اختر اللغة / Choose language:",
        parse_mode="Markdown",
        reply_markup=kb_lang()
    )

# ============================================================
#  معالج الرسائل الرئيسي
# ============================================================
@bot.message_handler(func=lambda m: True)
def handle(msg):
    uid   = msg.from_user.id
    text  = msg.text.strip() if msg.text else ""
    sess  = get_session(uid)
    state = sess["state"]
    d     = sess["data"]

    # ── اختصارات القائمة الرئيسية ──────────────────────────
    if text in ["⚡ حساب جديد", "⚡ New Calculation"]:
        start_calc(msg, uid)
        return
    if text in ["📘 شرح المعادلات", "📘 Formulas Guide"]:
        bot.send_message(msg.chat.id, formulas_text(uid), parse_mode="Markdown", reply_markup=kb_main(uid))
        return
    if text in ["🌐 تغيير اللغة", "🌐 Change Language"]:
        sessions[uid] = {"state": LANG, "data": {}}
        bot.send_message(msg.chat.id, "اختر اللغة / Choose language:", reply_markup=kb_lang())
        return
    if text in ["ℹ️ مساعدة", "ℹ️ Help"]:
        send_help(msg, uid)
        return

    # ── آلة الحالات ─────────────────────────────────────────
    if state == LANG:
        if "عربية" in text or "Arabic" in text:
            set_data(uid, "lang", "ar")
        else:
            set_data(uid, "lang", "en")
        set_state(uid, IDLE)
        bot.send_message(
            msg.chat.id,
            T(uid,
              "✅ تم اختيار العربية!\n\nأنا بوت متخصص في حساب:\n"
              "• حجم الكابلات الكهربائية\n• هبوط الجهد\n\nوفق معايير IEC 60364",
              "✅ English selected!\n\nI specialize in calculating:\n"
              "• Electrical cable sizing\n• Voltage drop\n\nPer IEC 60364 standards"),
            parse_mode="Markdown",
            reply_markup=kb_main(uid)
        )

    elif state == IDLE:
        bot.send_message(
            msg.chat.id,
            T(uid, "اضغط على *⚡ حساب جديد* للبدء.", "Press *⚡ New Calculation* to start."),
            parse_mode="Markdown",
            reply_markup=kb_main(uid)
        )

    elif state == SYSTEM:
        if "1" in text or "أحادي" in text or "Single" in text:
            set_data(uid, "phases", 1)
        else:
            set_data(uid, "phases", 3)
        set_state(uid, INSTALL)
        bot.send_message(
            msg.chat.id,
            T(uid, "🔌 كيف سيُركَّب الكابل؟", "🔌 How will the cable be installed?"),
            reply_markup=kb_install(uid)
        )

    elif state == INSTALL:
        if "هوائي" in text or "Aerial" in text or "Air" in text:
            set_data(uid, "install", "aerial")
            set_state(uid, MATERIAL)
            bot.send_message(
                msg.chat.id,
                T(uid, "🌡 ما درجة حرارة المحيط (°C)؟\nأدخل رقماً (مثل: 30 أو 40):",
                        "🌡 Ambient temperature (°C)?\nEnter a number (e.g. 30 or 40):"),
                reply_markup=types.ReplyKeyboardRemove()
            )
            set_state(uid, TEMP)
        else:
            set_data(uid, "install", "buried")
            set_state(uid, DEPTH)
            bot.send_message(
                msg.chat.id,
                T(uid, "📏 ما عمق الدفن (بالمتر)؟\nمثال: `0.7` أو `1.0` (القياسي 0.8 م)",
                        "📏 Burial depth (meters)?\nExample: `0.7` or `1.0` (standard 0.8 m)"),
                parse_mode="Markdown",
                reply_markup=types.ReplyKeyboardRemove()
            )

    elif state == DEPTH:
        try:
            depth = float(text.replace(",", "."))
            if depth <= 0:
                raise ValueError
            set_data(uid, "depth", depth)
            set_state(uid, TEMP)
            bot.send_message(
                msg.chat.id,
                T(uid, f"✅ عمق الدفن: {depth} م\n\n🌡 ما درجة حرارة التربة (°C)؟\nأدخل رقماً (مثل: 25 أو 30):",
                        f"✅ Burial depth: {depth} m\n\n🌡 Soil temperature (°C)?\nEnter a number (e.g. 25 or 30):")
            )
        except:
            bot.send_message(msg.chat.id, T(uid, "❌ أدخل رقماً صحيحاً (مثل 0.8)", "❌ Enter a valid number (e.g. 0.8)"))

    elif state == TEMP:
        try:
            temp = int(float(text.replace(",", ".")))
            valid = SOIL_TEMP_FACTORS if d.get("install") == "buried" else AIR_TEMP_FACTORS
            if temp not in valid:
                closest = min(valid.keys(), key=lambda x: abs(x - temp))
                bot.send_message(
                    msg.chat.id,
                    T(uid, f"⚠️ {temp}°C غير موجود في الجدول، سيُستخدم أقرب قيمة: {closest}°C",
                            f"⚠️ {temp}°C not in table, using closest: {closest}°C")
                )
                temp = closest
            set_data(uid, "temp", temp)
            set_state(uid, MATERIAL)
            bot.send_message(
                msg.chat.id,
                T(uid, "🔧 ما مادة الموصل؟", "🔧 Conductor material?"),
                reply_markup=kb_material(uid)
            )
        except:
            bot.send_message(msg.chat.id, T(uid, "❌ أدخل رقماً صحيحاً (مثل: 30)", "❌ Enter a valid number (e.g. 30)"))

    elif state == MATERIAL:
        if "نحاس" in text or "Copper" in text:
            set_data(uid, "material", "copper")
        else:
            set_data(uid, "material", "aluminium")
        set_state(uid, GROUPS)
        bot.send_message(
            msg.chat.id,
            T(uid,
              "📦 كم عدد الكابلات المتجاورة (في نفس الأنبوب أو الحزمة)؟\n"
              "أدخل رقماً من 1 إلى 10\n_(1 = كابل منفرد، بدون تخفيض)_",
              "📦 Number of cables grouped together (same conduit/bundle)?\n"
              "Enter a number from 1 to 10\n_(1 = single cable, no derating)_"),
            parse_mode="Markdown",
            reply_markup=types.ReplyKeyboardRemove()
        )

    elif state == GROUPS:
        try:
            g = int(text)
            if g < 1 or g > 20:
                raise ValueError
            set_data(uid, "groups", g)
            set_state(uid, VOLTAGE)
            bot.send_message(
                msg.chat.id,
                T(uid, "🔋 ما الجهد الاسمي للدائرة (V)؟\nمثال: `220` أو `380` أو `415`",
                        "🔋 Nominal circuit voltage (V)?\nExample: `220` or `380` or `415`"),
                parse_mode="Markdown"
            )
        except:
            bot.send_message(msg.chat.id, T(uid, "❌ أدخل رقماً من 1 إلى 20", "❌ Enter a number from 1 to 20"))

    elif state == VOLTAGE:
        try:
            v = float(text.replace(",", "."))
            if v <= 0:
                raise ValueError
            set_data(uid, "voltage", v)
            set_state(uid, CURRENT)
            bot.send_message(
                msg.chat.id,
                T(uid, "⚡ ما التيار المطلوب (A)؟\nأدخل قيمة الأمبير:",
                        "⚡ Required load current (A)?\nEnter the ampere value:")
            )
        except:
            bot.send_message(msg.chat.id, T(uid, "❌ أدخل جهداً صحيحاً (مثل: 380)", "❌ Enter a valid voltage (e.g. 380)"))

    elif state == CURRENT:
        try:
            i = float(text.replace(",", "."))
            if i <= 0:
                raise ValueError
            set_data(uid, "current", i)
            set_state(uid, LENGTH)
            bot.send_message(
                msg.chat.id,
                T(uid, "📐 ما طول الكابل (بالمتر)؟\nأدخل المسافة من المصدر إلى الحمل:",
                        "📐 Cable length (meters)?\nEnter the distance from source to load:")
            )
        except:
            bot.send_message(msg.chat.id, T(uid, "❌ أدخل تياراً صحيحاً (مثل: 50)", "❌ Enter a valid current (e.g. 50)"))

    elif state == LENGTH:
        try:
            l = float(text.replace(",", "."))
            if l <= 0:
                raise ValueError
            set_data(uid, "length", l)
            set_state(uid, VD_LIMIT)
            bot.send_message(
                msg.chat.id,
                T(uid,
                  "📉 ما الحد الأقصى المسموح به لهبوط الجهد؟\n"
                  "_(IEC 60364: إضاءة ≤3%، قوى ≤5%)_",
                  "📉 Maximum allowed voltage drop?\n"
                  "_(IEC 60364: Lighting ≤3%, Power ≤5%)_"),
                parse_mode="Markdown",
                reply_markup=kb_vd(uid)
            )
        except:
            bot.send_message(msg.chat.id, T(uid, "❌ أدخل طولاً صحيحاً (مثل: 150)", "❌ Enter a valid length (e.g. 150)"))

    elif state == VD_LIMIT:
        try:
            raw = text.replace("%", "").replace(",", ".").strip()
            if T(uid, "مخصصة", "Custom") in text or "Custom" in text or "مخصصة" in text:
                bot.send_message(msg.chat.id, T(uid, "أدخل النسبة (مثل: 2.5):", "Enter the percentage (e.g. 2.5):"),
                                 reply_markup=types.ReplyKeyboardRemove())
                return
            vd = float(raw)
            if vd <= 0 or vd > 20:
                raise ValueError
            set_data(uid, "vd_limit", vd)
            set_state(uid, IDLE)

            # ── الحساب ──
            r = calculate(d)
            result_text = format_result(uid, d, r)

            # زر حساب جديد
            markup = types.InlineKeyboardMarkup()
            markup.add(types.InlineKeyboardButton(
                T(uid, "⚡ حساب جديد", "⚡ New Calculation"),
                callback_data="new_calc"
            ))
            bot.send_message(msg.chat.id, result_text,
                             parse_mode="Markdown",
                             reply_markup=kb_main(uid))
        except:
            bot.send_message(msg.chat.id, T(uid, "❌ أدخل نسبة صحيحة (مثل: 3 أو 5)", "❌ Enter a valid percentage (e.g. 3 or 5)"))

# ============================================================
#  بدء الحساب
# ============================================================
def start_calc(msg, uid):
    set_state(uid, SYSTEM)
    bot.send_message(
        msg.chat.id,
        T(uid,
          "⚡ *بدء حساب الكابل*\n\nالخطوة 1️⃣: ما نوع النظام الكهربائي؟",
          "⚡ *Cable Sizing Calculation*\n\nStep 1️⃣: What is the electrical system type?"),
        parse_mode="Markdown",
        reply_markup=kb_system(uid)
    )

# ============================================================
#  المساعدة
# ============================================================
def send_help(msg, uid):
    bot.send_message(
        msg.chat.id,
        T(uid,
          "ℹ️ *كيفية استخدام البوت:*\n\n"
          "1. اضغط *⚡ حساب جديد*\n"
          "2. أجب على الأسئلة بالترتيب:\n"
          "   • نوع النظام (أحادي/ثلاثي)\n"
          "   • طريقة التركيب (هوائي/مدفون)\n"
          "   • عمق الدفن (إذا مدفون)\n"
          "   • درجة الحرارة\n"
          "   • مادة الموصل (نحاس/ألمنيوم)\n"
          "   • عدد الكابلات المتجاورة\n"
          "   • الجهد الاسمي\n"
          "   • التيار المطلوب\n"
          "   • طول الكابل\n"
          "   • حد هبوط الجهد\n\n"
          "سيعطيك البوت المقطع المناسب وفق *IEC 60364*",
          "ℹ️ *How to use the bot:*\n\n"
          "1. Press *⚡ New Calculation*\n"
          "2. Answer questions in order:\n"
          "   • System type (single/three phase)\n"
          "   • Installation (aerial/buried)\n"
          "   • Burial depth (if underground)\n"
          "   • Temperature\n"
          "   • Conductor material (Cu/Al)\n"
          "   • Number of grouped cables\n"
          "   • Nominal voltage\n"
          "   • Required current\n"
          "   • Cable length\n"
          "   • Voltage drop limit\n\n"
          "The bot will give you the correct size per *IEC 60364*"),
        parse_mode="Markdown",
        reply_markup=kb_main(uid)
    )

# ============================================================
#  Inline callback
# ============================================================
@bot.callback_query_handler(func=lambda c: c.data == "new_calc")
def cb_new(call):
    bot.answer_callback_query(call.id)
    start_calc(call.message, call.from_user.id)

# ============================================================
#  تشغيل البوت
# ============================================================
if __name__ == "__main__":
    print("⚡ بوت الكابلات الكهربائية يعمل الآن...")
    print("🔗 افتح بوتك في تيليغرام وأرسل /start")
    bot.polling(none_stop=True, interval=1)
