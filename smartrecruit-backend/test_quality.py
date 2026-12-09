import unittest
from resume_quality import normalize_skills,experience_proposal
from quality_cases import CASES

class Quality(unittest.TestCase):
 def test_fifteen_grounded_scenarios(self):
  for case in CASES:
   with self.subTest(case=case['id']):
    # Deliberately bad model labels: verify splitting and canonicalization independently.
    from resume_quality import sentences
    raw=[{'name':'длинная фраза','evidence':sentence} for _,_,sentence in sentences(case['text'])]
    skills,uncertain=normalize_skills(raw,case['text'])
    self.assertEqual({s['name'] for s in skills},set(case['skills']))
    self.assertTrue(set(case.get('uncertain',[]))<={s['name'] for s in uncertain})
    self.assertTrue(all(s['evidence'] in case['text'] for s in skills))
    proposal=experience_proposal([s['evidence'] for s in raw],case['text'])
    self.assertEqual(proposal['years'],case['years'])
 def test_aliases_and_no_invention(self):
  skills,_=normalize_skills([{'name':'Kubernetes','evidence':'Работал с JS и PostgreSQL'}],'Работал с JS и PostgreSQL.')
  self.assertEqual({s['name'] for s in skills},{'JavaScript','Postgres'})
 def test_technology_experience_not_general(self):
  proposal=experience_proposal(['Опыт работы с Python 2 года'],'Опыт работы с Python 2 года.')
  self.assertIsNone(proposal['years'])
 def test_explicit_source_fallback_is_labelled(self):
  proposal=experience_proposal([],'Общий стаж 5 лет.')
  self.assertEqual(proposal['years'],5);self.assertEqual(proposal['origin'],'source_rule')
 def test_dates_merge_not_sum(self):
  text='Работал с 2021 по 2024 год. Работал с 2023 по 2025 год.'
  p=experience_proposal(['Работал с 2021 по 2024 год','Работал с 2023 по 2025 год'],text)
  self.assertEqual(p['years'],4);self.assertEqual(p['status'],'estimated')
 def test_approximate_duration_and_conflicting_timeline(self):
  self.assertEqual(experience_proposal([],'Около 3 лет работаю разработчиком.')['status'],'estimated')
  self.assertIsNone(experience_proposal([],'Общий стаж 2 года. Работал разработчиком с 2021 по 2025 год.')['years'])
 def test_no_future_dates(self):
  self.assertIsNone(experience_proposal(['Работал с 2021 по 2099 год'],'Работал с 2021 по 2099 год.')['years'])
if __name__=='__main__':unittest.main()
