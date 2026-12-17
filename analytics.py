"""Analytics layer: pandas + numpy for numbers, seaborn + matplotlib for charts.

Charts are drawn on matplotlib Figure objects (thread-safe, no pyplot state) and
returned as base64 PNG data-URIs so templates can embed them with <img src=...>.
"""
import base64
import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402  (only for rc / style)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import seaborn as sns  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

import config  # noqa: E402
from db import df  # noqa: E402
from utils import grade_for  # noqa: E402

# One restrained palette, fixed order: blue, orange, aqua, yellow
BLUE, ORANGE, AQUA, YELLOW = "#2a78d6", "#eb6834", "#1baf7a", "#eda100"
RED = "#d03b3b"
SURFACE, INK, MUTED, GRID = "#fcfcfb", "#52514e", "#898781", "#e1e0d9"
EXAM_COLORS = [BLUE, ORANGE, AQUA]

sns.set_theme(style="whitegrid", rc={
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "axes.edgecolor": GRID,
    "grid.color": GRID, "grid.linewidth": 0.8, "axes.labelcolor": INK, "text.color": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlesize": 12, "axes.titleweight": "bold",
    "axes.titlecolor": "#0b0b0b", "axes.titlelocation": "left", "font.size": 10,
    "axes.spines.top": False, "axes.spines.right": False,
})


def _fig(w=6.4, h=3.4):
    fig = Figure(figsize=(w, h), dpi=110, facecolor=SURFACE)
    ax = fig.subplots()
    ax.grid(axis="x", visible=False)   # horizontal gridlines only; keeps bars clean
    return fig, ax


def _uri(fig):
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=SURFACE)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _empty(title):
    fig, ax = _fig()
    ax.set_title(title)
    ax.text(0.5, 0.5, "No data yet", ha="center", va="center", color=MUTED, transform=ax.transAxes)
    ax.set_axis_off()
    return _uri(fig)


def _label_bars(ax, fmt="{:.0f}", suffix=""):
    for c in ax.containers:
        ax.bar_label(c, labels=[fmt.format(v) + suffix for v in c.datavalues], padding=2, fontsize=8, color=INK)


# ======================= data frames =======================
def attendance_pct(where="", args=()):
    """Attendance % per student/course. Late counts as present."""
    d = df(f"""SELECT a.student_id, a.course_id, c.name AS course, c.code,
                      SUM(a.status!='Absent') AS present, COUNT(*) AS total
               FROM attendance a JOIN courses c ON c.id=a.course_id
               {where} GROUP BY a.student_id, a.course_id""", args)
    if not d.empty:
        d["pct"] = np.round(d["present"] / d["total"] * 100, 1)
    return d


def marks_df(where="", args=()):
    return df(f"""SELECT m.student_id, m.course_id, c.name AS course, c.code, c.credits, c.semester,
                         m.exam_type, m.marks, m.max_marks, u.full_name AS student, s.roll_no, s.dept_id, d.code AS dept
                  FROM marks m JOIN courses c ON c.id=m.course_id
                  JOIN students s ON s.user_id=m.student_id JOIN users u ON u.id=s.user_id
                  JOIN departments d ON d.id=s.dept_id {where}""", args)


def course_results(m):
    """Collapse exam rows to one row per (student, course) with total %, grade, grade point."""
    if m.empty:
        return pd.DataFrame(columns=["student_id", "course_id", "course", "credits", "pct", "grade", "gp"])
    r = (m.groupby(["student_id", "course_id", "course", "credits"], as_index=False)
           .agg(marks=("marks", "sum"), max_marks=("max_marks", "sum")))
    r["pct"] = np.round(r["marks"] / r["max_marks"] * 100, 1)
    g = r["pct"].apply(grade_for)
    r["grade"] = [x[0] for x in g]
    r["gp"] = [x[1] for x in g]
    return r


def sgpa(results):
    if results.empty:
        return 0.0
    return round(float(np.average(results["gp"], weights=results["credits"])), 2)


def student_summary(sid):
    """All headline numbers for one student."""
    att = attendance_pct("WHERE a.student_id=?", (sid,))
    res = course_results(marks_df("WHERE m.student_id=?", (sid,)))
    fees = df("SELECT amount, paid FROM fees WHERE student_id=?", (sid,))
    overall_att = round(float(att["present"].sum() / att["total"].sum() * 100), 1) if not att.empty else 0.0
    return {
        "attendance": att.to_dict("records"), "overall_attendance": overall_att,
        "low_attendance": [r for r in att.to_dict("records") if r["pct"] < config.MIN_ATTENDANCE],
        "results": res.to_dict("records"),
        "avg_pct": round(float(res["pct"].mean()), 1) if not res.empty else 0.0,
        "sgpa": sgpa(res),
        "fee_total": float(fees["amount"].sum()), "fee_paid": float(fees["paid"].sum()),
        "fee_due": float(fees["amount"].sum() - fees["paid"].sum()),
    }


# ======================= student / parent charts =======================
def chart_student_attendance(sid):
    d = attendance_pct("WHERE a.student_id=?", (sid,))
    if d.empty:
        return _empty("Attendance by course")
    fig, ax = _fig()
    colors = [BLUE if p >= config.MIN_ATTENDANCE else ORANGE for p in d["pct"]]
    ax.bar(d["code"], d["pct"], color=colors, width=0.55)
    ax.axhline(config.MIN_ATTENDANCE, color=MUTED, ls="--", lw=1)
    ax.set_ylim(0, 110)
    ax.set_ylabel("Attendance %")
    ax.set_title(f"Attendance by course (dashed line = {config.MIN_ATTENDANCE}% minimum)", fontsize=10.5)
    _label_bars(ax, "{:.0f}", "%")
    return _uri(fig)


def chart_student_marks(sid):
    m = marks_df("WHERE m.student_id=?", (sid,))
    if m.empty:
        return _empty("Marks by exam")
    m["pct"] = m["marks"] / m["max_marks"] * 100
    order = [e for e, _ in config.EXAMS]
    fig, ax = _fig(6.8, 3.6)
    sns.barplot(data=m, x="code", y="pct", hue="exam_type", hue_order=order, palette=EXAM_COLORS, ax=ax, width=0.7)
    ax.set_ylim(0, 110)
    ax.set_xlabel("")
    ax.set_ylabel("Score %")
    ax.set_title("Score % by exam")
    ax.legend(title="", frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.0), fontsize=8)
    return _uri(fig)


def chart_student_trend(sid):
    d = df("""SELECT date, SUM(status!='Absent')*100.0/COUNT(*) AS pct FROM attendance
              WHERE student_id=? GROUP BY date ORDER BY date""", (sid,))
    if d.empty:
        return _empty("Daily attendance trend")
    d["date"] = pd.to_datetime(d["date"])
    d["rolling"] = d["pct"].rolling(5, min_periods=1).mean()
    fig, ax = _fig()
    ax.plot(d["date"], d["rolling"], color=BLUE, lw=2)
    ax.scatter(d["date"].iloc[-1:], d["rolling"].iloc[-1:], color=BLUE, s=36, zorder=3, edgecolor=SURFACE, linewidth=2)
    ax.set_ylim(0, 105)
    ax.set_ylabel("5-day average %")
    ax.set_title("Attendance trend (last 6 weeks)")
    fig.autofmt_xdate(rotation=0, ha="center")
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%d %b"))
    return _uri(fig)


# ======================= teacher charts =======================
def chart_course_marks(course_id):
    r = course_results(marks_df("WHERE m.course_id=?", (course_id,)))
    if r.empty:
        return _empty("Score distribution")
    fig, ax = _fig()
    sns.histplot(r["pct"], bins=np.arange(0, 101, 10), kde=len(r) > 3, color=BLUE, ax=ax, edgecolor=SURFACE)
    ax.axvline(r["pct"].mean(), color=ORANGE, lw=2)
    ax.text(r["pct"].mean() + 1, ax.get_ylim()[1] * 0.92, f"mean {r['pct'].mean():.1f}%", color=INK, fontsize=8)
    ax.set_xlabel("Total score %")
    ax.set_ylabel("Students")
    ax.set_title("Score distribution")
    return _uri(fig)


def chart_course_exam_box(course_id):
    m = marks_df("WHERE m.course_id=?", (course_id,))
    if m.empty:
        return _empty("Performance by exam")
    m["pct"] = m["marks"] / m["max_marks"] * 100
    fig, ax = _fig()
    sns.boxplot(data=m, x="exam_type", y="pct", order=[e for e, _ in config.EXAMS], palette=EXAM_COLORS,
                hue="exam_type", legend=False, ax=ax, width=0.5, linewidth=1.2, fliersize=3)
    ax.set_xlabel("")
    ax.set_ylabel("Score %")
    ax.set_ylim(0, 105)
    ax.set_title("Performance by exam")
    return _uri(fig)


def chart_course_attendance(course_id):
    d = attendance_pct("WHERE a.course_id=?", (course_id,))
    if d.empty:
        return _empty("Student attendance")
    names = df("SELECT user_id, full_name FROM students s JOIN users u ON u.id=s.user_id")
    d = d.merge(names, left_on="student_id", right_on="user_id").sort_values("pct")
    fig, ax = _fig(6.4, max(3.0, 0.28 * len(d) + 1))
    ax.barh(d["full_name"], d["pct"], color=[BLUE if p >= config.MIN_ATTENDANCE else ORANGE for p in d["pct"]], height=0.6)
    ax.axvline(config.MIN_ATTENDANCE, color=MUTED, ls="--", lw=1)
    ax.set_xlim(0, 105)
    ax.set_xlabel("Attendance %  (orange = below minimum)")
    ax.set_title("Student attendance")
    ax.tick_params(axis="y", labelsize=8)
    return _uri(fig)


def chart_teacher_courses(teacher_id):
    r = course_results(marks_df("WHERE c.teacher_id=?", (teacher_id,)))
    if r.empty:
        return _empty("Average score per course")
    a = r.groupby("course", as_index=False)["pct"].mean().sort_values("pct")
    fig, ax = _fig()
    ax.barh(a["course"], a["pct"], color=BLUE, height=0.55)
    ax.set_xlim(0, 105)
    ax.set_xlabel("Average score %")
    ax.set_title("Average score per course")
    for i, v in enumerate(a["pct"]):
        ax.text(v + 1, i, f"{v:.1f}", va="center", fontsize=8, color=INK)
    return _uri(fig)


# ======================= admin charts =======================
def chart_dept_students():
    d = df("SELECT d.code, COUNT(*) AS n FROM students s JOIN departments d ON d.id=s.dept_id GROUP BY d.code")
    if d.empty:
        return _empty("Students per department")
    fig, ax = _fig()
    ax.bar(d["code"], d["n"], color=BLUE, width=0.5)
    _label_bars(ax)
    ax.set_ylabel("Students")
    ax.set_title("Students per department")
    return _uri(fig)


def chart_fees():
    d = df("""SELECT d.code, SUM(f.paid) AS Collected, SUM(f.amount-f.paid) AS Pending
              FROM fees f JOIN students s ON s.user_id=f.student_id JOIN departments d ON d.id=s.dept_id
              GROUP BY d.code""")
    if d.empty:
        return _empty("Fees by department")
    d = d.set_index("code") / 1000
    fig, ax = _fig()
    x = np.arange(len(d))
    ax.bar(x, d["Collected"], color=BLUE, width=0.5, label="Collected")
    ax.bar(x, d["Pending"], bottom=d["Collected"] + 0.8, color=ORANGE, width=0.5, label="Pending")
    ax.set_xticks(x, d.index)
    ax.set_ylabel("Amount (₹ thousand)")
    ax.set_title("Fees collected vs pending")
    ax.set_ylim(0, (d["Collected"] + d["Pending"]).max() * 1.22)
    ax.legend(frameon=False, fontsize=8, ncol=2, loc="upper left")
    return _uri(fig)


def chart_grade_dist():
    r = course_results(marks_df())
    if r.empty:
        return _empty("Grade distribution")
    order = ["O", "A+", "A", "B", "C", "P", "F"]
    fig, ax = _fig()
    sns.countplot(data=r, x="grade", order=order, color=BLUE, ax=ax, width=0.6)
    _label_bars(ax)
    ax.set_xlabel("Grade")
    ax.set_ylabel("Course results")
    ax.set_title("Grade distribution (all courses)")
    return _uri(fig)


def chart_dept_heatmap():
    r = course_results(marks_df())
    if r.empty:
        return _empty("Average score by department & semester")
    meta = df("SELECT s.user_id AS student_id, d.code AS dept, s.semester FROM students s JOIN departments d ON d.id=s.dept_id")
    r = r.merge(meta, on="student_id")
    pivot = r.pivot_table(index="dept", columns="semester", values="pct", aggfunc="mean")
    fig, ax = _fig(5.4, 3.4)
    sns.heatmap(pivot, annot=True, fmt=".1f", cmap=sns.light_palette(BLUE, as_cmap=True), cbar=False,
                linewidths=2, linecolor=SURFACE, ax=ax, annot_kws={"fontsize": 10})
    ax.set_xlabel("Semester")
    ax.set_ylabel("")
    ax.set_title("Average score % by department & semester")
    ax.grid(False)
    return _uri(fig)


def chart_att_vs_marks():
    a = attendance_pct().groupby("student_id")[["present", "total"]].sum()
    if a.empty:
        return _empty("Attendance vs score")
    a["att"] = a["present"] / a["total"] * 100
    r = course_results(marks_df()).groupby("student_id")["pct"].mean()
    j = a.join(r, how="inner")
    fig, ax = _fig()
    sns.regplot(data=j, x="att", y="pct", ax=ax, color=BLUE, scatter_kws={"s": 28, "alpha": .8, "edgecolor": SURFACE},
                line_kws={"color": ORANGE, "lw": 2})
    corr = np.corrcoef(j["att"], j["pct"])[0, 1]
    ax.set_xlabel("Attendance %")
    ax.set_ylabel("Average score %")
    ax.set_title(f"Attendance vs score (correlation r = {corr:.2f})")
    return _uri(fig)


# ======================= tables for exports =======================
def student_report_frame():
    """One row per student: attendance %, avg %, SGPA, fees due - used for CSV export."""
    base = df("""SELECT s.user_id AS student_id, s.roll_no, u.full_name AS name, d.code AS dept, s.semester
                 FROM students s JOIN users u ON u.id=s.user_id JOIN departments d ON d.id=s.dept_id ORDER BY s.roll_no""")
    a = attendance_pct().groupby("student_id")[["present", "total"]].sum()
    a["attendance_pct"] = (a["present"] / a["total"] * 100).round(1)
    res = course_results(marks_df())
    g = res.groupby("student_id").apply(
        lambda x: pd.Series({"avg_score_pct": round(x["pct"].mean(), 1), "sgpa": sgpa(x)}), include_groups=False)
    f = df("SELECT student_id, SUM(amount-paid) AS fee_due FROM fees GROUP BY student_id").set_index("student_id")
    return base.merge(a[["attendance_pct"]], left_on="student_id", right_index=True, how="left") \
               .merge(g, left_on="student_id", right_index=True, how="left") \
               .merge(f, left_on="student_id", right_index=True, how="left").drop(columns="student_id")
