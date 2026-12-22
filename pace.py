"""Chronological clean-lap regression. Run after telemetry.py ... R ... for several rounds."""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder,StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression,Ridge
from sklearn.metrics import mean_absolute_error
def main():
    frames=[]
    for f in sorted(Path('local/telemetry').glob('*/*/R/laps.parquet'),key=lambda p:(int(p.parts[-4]),int(p.parts[-3]))):
        a=pd.read_parquet(f)
        a=a[a.IsAccurate.fillna(False)&a.PitInTime.isna()&a.PitOutTime.isna()&(a.TrackStatus=='1')&a.LapTime.notna()].copy()
        a['seconds']=a.LapTime.dt.total_seconds()
        a['relative']=a.seconds-a.groupby('LapNumber').seconds.transform('median')
        a['previous']=a.sort_values('LapNumber').groupby('Driver').relative.shift()
        a['event']=str(f.parent);frames.append(a)
    if len(frames)<3:raise SystemExit('Collect at least three races')
    d=pd.concat(frames[:-1],ignore_index=True);hold=frames[-1]
    num=['TyreLife','LapNumber','Stint','previous'];cat=['Compound','Driver','Team']
    p=ColumnTransformer([('num',make_pipeline(SimpleImputer(strategy='median',add_indicator=True),StandardScaler()),num),
          ('cat',make_pipeline(SimpleImputer(strategy='most_frequent'),OneHotEncoder(handle_unknown='ignore',drop='first')),cat)])
    print('Train-only Spearman correlations');print(d[num+['relative']].corr(method='spearman'))
    print('Zero relative pace MAE',mean_absolute_error(hold.relative,np.zeros(len(hold))))
    for estimator in [LinearRegression(),Ridge(alpha=10)]:
        m=make_pipeline(p,estimator).fit(d[num+cat],d.relative)
        print(estimator,'held-out MAE (s)',mean_absolute_error(hold.relative,m.predict(hold[num+cat])))
if __name__=='__main__':main()
