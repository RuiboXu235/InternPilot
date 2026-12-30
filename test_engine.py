import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import engine as e
from openpyxl import load_workbook
class Test(unittest.TestCase):
    def setUp(self):
        self.p=e.profile()
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        h=patch.object(e,'HOME',Path(t.name))
        h.start()
        self.addCleanup(h.stop)
        self.c=e.db()
        self.addCleanup(self.c.close)
        self.j=dict(title='Data Science Intern Summer 2027',company='Sample',location='Seattle, WA',url='https://example.com/job/1',description='Data Science Master Python SQL. No future visa sponsorship.',source='Lever',posted='',active=True)
    def add(self,**kw):
        with self.c:e.ingest(self.c,[dict(self.j,**kw)],self.p,e.config(self.c),{'新增':0})
        return e.rows(self.c)[0]
    def test_status(self):
        j=self.add()
        self.assertFalse(j['blocked'])
        self.assertTrue(j['questions'])
        self.assertTrue(self.add(active=False)['blocked'])
        self.assertFalse(self.add(active=True)['blocked'])
        self.add(url=self.j['url']+'?utm_source=x')
        self.assertEqual(len(e.rows(self.c)),1)
        with self.assertRaises(ValueError):e.update(self.c,j,'expired')
    def test_excel(self):
        self.add(company='=1+1')
        e.export(self.c)
        s=load_workbook(e.HOME/'applications.xlsx').active
        self.assertEqual(s['A2'].data_type,'s')
        self.assertEqual(s['G2'].hyperlink.target,self.j['url'])
    def test_score(self):
        j=self.add()
        self.assertTrue(70<=j['score']<=100)
        self.assertNotIn('Tableau',e.documents(j,self.p)[0]['resume'])
        self.assertTrue(self.add(description='Must be a US citizen')['blocked'])
