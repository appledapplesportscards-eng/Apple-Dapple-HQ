import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'orchestrator'))
from core import ROLES,margin,campaign,choose_role
class Smoke(unittest.TestCase):
 def test_roles(self):
  roles=[role for team in ROLES.values() for role in team]
  self.assertEqual(len(ROLES),15)
  self.assertEqual(len(roles),69)
  self.assertEqual(len(set(roles)),69)
 def test_math(self):self.assertEqual(margin(dict(buy=40,sale=75,fee=13.25,ship=5,fixed=.3))['profit'],'19.76')
 def test_campaign(self):
  a=campaign(dict(csv='email,name\nsample@example.com,Sample',subject='Hi {name}',body='Hello {name}'))
  self.assertEqual(a['preview'][0]['subject'],'Hi Sample')
  self.assertIn('No message',a['status'])
 def test_route(self):self.assertEqual(choose_role('calculate Whatnot price')[0],'Sports Cards')
 def test_lex_and_quick(self):
  from core import route
  self.assertEqual(choose_role('Review this legal contract')[0],'Legal & Documents')
  self.assertIn('here',route('Hello')['draft'])
 def test_qa_revision(self):
  from unittest.mock import patch
  from core import route
  with patch('core.llm',side_effect=['draft error','REVISE\nFix the error','corrected draft','PASS\nInternal consistency checked']):
   r=route('Write eBay draft')
  self.assertTrue(r['revised'])
  self.assertEqual(r['draft'],'corrected draft')
  self.assertEqual(r['review_verdict'],'PASS')
if __name__=='__main__':unittest.main()
