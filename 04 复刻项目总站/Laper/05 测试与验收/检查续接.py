"""Verify the local motion planner without making any model requests."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'04 程序源码'))
import studio


class Continuation(unittest.TestCase):
    layers=[
        ['R','#bbddff',0,0,0,0,0,0,1000,1000],
        ['R','#224477',0,0,0,0,0,780,1000,1000],
        ['P','#ffffff',0,0,0,0,700,780,750,130,790,130,840,780],
        ['R','#aa2233',0,0,0,0,734,315,806,385],
        ['P','#ffffff',205,0,3,6,80,820,210,820,210,620],
    ]

    def test_geometry(self):
        plan={'moves':[[2,120,0,0,0],[4,115,0,2,4]],'add':[[1,['E','#f9bb00',0,140,0,0,120,240,220,340]]]}
        result=studio.continue_motion(self.layers,json.dumps(plan))
        layers=studio.animation_layers(result,[360])[0]
        self.assertEqual(layers[2:5],self.layers[1:4])
        self.assertEqual(layers[5][6:],[285,820,415,820,415,620])
        self.assertEqual(layers[5][2:6],[115,0,2,4])
        self.assertEqual(layers[1][0],'E')

    def test_invalid_plans(self):
        for moves in ([[4,1050,0,0,0]],[[5,1,0,0,0]],[[4,2,0,0,0]]*2,[[4,0,0,0,0]]):
            with self.assertRaises(ValueError):
                studio.continue_motion(self.layers,json.dumps(dict(moves=moves,add=[])))

    def test_edge(self):
        with self.assertRaises(ValueError):
            studio.end_coordinates(['R','#fff000',8,0,0,0,950,200,999,230])

if __name__=='__main__':
    unittest.main()
