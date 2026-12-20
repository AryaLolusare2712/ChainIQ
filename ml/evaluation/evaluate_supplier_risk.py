import json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.metrics import f1_score, classification_report
from xgboost import XGBClassifier
from app.planning_features import RISK_FEATURES

root=Path(__file__).resolve().parents[2]
rows=pd.read_csv(root/'ml/datasets/supplier-risk.csv.gz',parse_dates=['origin','end'])
train=rows[rows.end<'2017-11-01']
valid=rows[(rows.origin>='2017-11-01') & (rows.end<'2018-04-01')]
test=rows[rows.origin>='2018-04-01']
candidates={
  'balanced_forest_8':RandomForestClassifier(n_estimators=90,min_samples_leaf=8,class_weight='balanced',random_state=42,n_jobs=2),
  'balanced_forest_20':RandomForestClassifier(n_estimators=200,min_samples_leaf=20,class_weight='balanced',random_state=42,n_jobs=2),
  'balanced_extra_10':ExtraTreesClassifier(n_estimators=200,min_samples_leaf=10,class_weight='balanced',random_state=42,n_jobs=2),
  'balanced_extra_30':ExtraTreesClassifier(n_estimators=200,min_samples_leaf=30,class_weight='balanced',random_state=42,n_jobs=2),
  'balanced_hist':HistGradientBoostingClassifier(max_iter=150,max_leaf_nodes=10,l2_regularization=5,class_weight='balanced',random_state=42),
  'xgb_weighted':XGBClassifier(n_estimators=150,max_depth=3,learning_rate=.04,random_state=42,n_jobs=2),
}
from sklearn.utils.class_weight import compute_sample_weight
validation={}
for name,model in candidates.items():
    weights=compute_sample_weight('balanced',train.target) if name=='xgb_weighted' else None
    model.fit(train[RISK_FEATURES],train.target,sample_weight=weights)
    prediction=model.predict(valid[RISK_FEATURES])
    validation[name]=float(f1_score(valid.target,prediction,labels=[0,1,2],average='macro'))
winner=max(validation,key=validation.get)
def result(model):
    pred=model.predict(test[RISK_FEATURES])
    return classification_report(test.target,pred,labels=[0,1,2],target_names=['Low','Medium','High'],output_dict=True,zero_division=0)
report={'selection':'validation macro F1, train only, no test tuning','validation_macro_f1':validation,
        'winner':winner,'winner_test':result(candidates[winner]),'current_test':result(candidates['balanced_forest_8']),
        'caveat':'Conditional on at least one future delivery; overlapping supplier windows are correlated.'}
path=root/'ml/evaluation/supplier-risk-experiment.json'
path.write_text(json.dumps(report,indent=2),encoding='utf-8')
print('Validation:',validation)
print('Winner:',winner,'test macro F1:',report['winner_test']['macro avg']['f1-score'],'baseline:',report['current_test']['macro avg']['f1-score'])

