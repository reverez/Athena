import unittest
from restricted_statements import parse,run
class Interpreter(unittest.TestCase):
    def test_statements(self):
        b=parse("def transform(x):\n    y=abs(x)\n    if y%2==0:\n        return y//2\n    return y+1")
        self.assertEqual([run(b,x) for x in (-4,-3,0,7)],[2,4,0,8])
    def test_zero(self):
        self.assertEqual(run(parse("def transform(x):\n    return 0 if x==0 else 5"),0),0)
    def test_reject(self):
        for s in ("import os","def transform(x):\n    return open('a')","def transform(x):\n    while True: pass","def transform(x):\n    return x.__class__","def transform(x):\n    return [a for a in x]","def transform(x):\n    x=2\n    return x","def transform(x):\n    return __import__('os')"):
            with self.assertRaises(ValueError): parse(s)
    def test_missing_return(self):
        with self.assertRaises(ValueError): run(parse("def transform(x):\n    y=1"),1)
if __name__=="__main__": unittest.main(verbosity=2)
