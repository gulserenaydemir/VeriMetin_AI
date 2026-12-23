"""Kullanım: python train.py data.csv  (sütunlar: text,label ; 0=insan, 1=AI)"""
import sys, joblib, pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline

df = pd.read_csv(sys.argv[1]).dropna(subset=["text", "label"]).drop_duplicates("text")
a, b, ya, yb = train_test_split(df.text, df.label.astype(int), test_size=0.2, stratify=df.label, random_state=42)
m = make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), max_features=50000, sublinear_tf=True),
                  LogisticRegression(max_iter=2000, class_weight="balanced"))
m.fit(a, ya)
print(classification_report(yb, m.predict(b), target_names=["insan", "AI"]))
joblib.dump(m, "model.joblib", compress=3)
