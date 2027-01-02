import unittest
from datetime import date
from scripts.report_calendar import plan, verify, closure_type

D = date.fromisoformat
CAL = {"years":{"2026":["2026-12-25"], "2027":["2027-01-01","2027-02-02","2027-02-03","2027-02-04","2027-02-05","2027-02-08","2027-02-09","2027-02-10"]},"extra":[]}

class CalendarTests(unittest.TestCase):
    def week(self, a, b):
        return plan(D(a),D(b),CAL)

    def test_new_year(self):
        prior, days = self.week("2026-12-28","2027-01-01")
        self.assertEqual(prior,D("2026-12-24"))
        self.assertEqual(days,[date(2026,12,d) for d in range(28,32)])

    def test_new_year_baseline(self):
        prior, days=self.week("2027-01-04","2027-01-08")
        self.assertEqual(prior,D("2026-12-31"))
        self.assertEqual(len(days),5)

    def test_two_months(self):
        prior, days=self.week("2027-03-29","2027-04-02")
        self.assertEqual([d.month for d in days],[3,3,3,4,4])

    def test_spring(self):
        self.assertEqual(self.week("2027-02-08","2027-02-12"),
                         (D("2027-02-01"),[D("2027-02-11"),D("2027-02-12")]))

    def test_extended_closure(self):
        self.assertEqual(plan(D("2027-02-01"),D("2027-02-05"),dict(CAL,extra=["2027-02-01"])),(None,[]))

    def test_partial_and_duplicate(self):
        prior, days=self.week("2026-12-28","2027-01-01")
        verify([prior,*days],prior,days)
        for observed in (days,[prior,*days[:-1]],[prior,*days,days[-1]],[prior,*days,D("2027-01-01")]):
            with self.assertRaises(ValueError):
                verify(observed,prior,days)

    def test_unknown_calendar(self):
        with self.assertRaises(ValueError):
            self.week("2027-12-27","2028-01-01")

    def test_typhoon_and_special_session(self):
        cal=dict(CAL, extra=["2026-12-30"], causes={"2026-12-30":"颱風"},
                 special={"2026":["2026-12-31"]})
        prior, days=plan(D("2026-12-28"),D("2027-01-01"),cal)
        self.assertEqual(days,[date(2026,12,n) for n in (28,29,31)])
        with self.assertRaises(ValueError):
            verify([prior,*days,D("2026-12-30")], prior, days)

    def test_unsynced_closure(self):
        prior, days=self.week("2026-12-28","2027-01-01")
        with self.assertRaises(ValueError):
            verify([prior,*[d for d in days if d.day != 30]],prior,days)

    def test_calendar_overlap(self):
        cal=dict(CAL,extra=["2027-01-01","2026-12-30"],causes={"2026-12-30":"颱風"})
        self.assertEqual(closure_type(cal,D("2027-01-01")),"例行休市")
        self.assertEqual(closure_type(cal,D("2026-12-30")),"颱風")

    def test_emergency_closure_after_holiday(self):
        from scripts.report_calendar import closed_day, latest_session
        cal=dict(CAL,extra=['2027-01-04'],special={'2027':['2027-01-05']})
        self.assertTrue(closed_day(D('2027-01-04'),cal))
        self.assertEqual(latest_session(D('2027-01-04'),cal),D('2026-12-31'))
        self.assertFalse(closed_day(D('2027-01-05'),cal))
