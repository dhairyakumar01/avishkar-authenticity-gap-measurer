import os
import pandas as pd
import numpy as np
import xlwt

out_dir = r"C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer\data\test_uploads"
os.makedirs(out_dir, exist_ok=True)

np.random.seed(42)
n = 60
real_df = pd.DataFrame({
    "age": np.random.randint(20, 70, size=n),
    "balance": np.random.uniform(100, 10000, size=n).round(2),
    "duration": np.random.randint(30, 600, size=n),
    "education": np.random.choice(["primary", "secondary", "tertiary"], size=n),
    "outcome": np.random.choice(["yes", "no"], size=n, p=[0.4, 0.6])
})

synth_df = pd.DataFrame({
    "age": np.random.randint(20, 70, size=n),
    "balance": np.random.uniform(100, 10000, size=n).round(2),
    "duration": np.random.randint(30, 600, size=n),
    "education": np.random.choice(["primary", "secondary", "tertiary"], size=n),
    "outcome": np.random.choice(["yes", "no"], size=n, p=[0.4, 0.6])
})

# Save standard CSVs
real_df.to_csv(os.path.join(out_dir, "real_valid.csv"), index=False)
synth_df.to_csv(os.path.join(out_dir, "synth_valid.csv"), index=False)

# Save .xlsx files
real_df.to_excel(os.path.join(out_dir, "real_valid.xlsx"), index=False, engine="openpyxl")
synth_df.to_excel(os.path.join(out_dir, "synth_valid.xlsx"), index=False, engine="openpyxl")

# Save legacy .xls using xlwt directly
wb = xlwt.Workbook()
ws = wb.add_sheet("Sheet1")
for col_idx, col_name in enumerate(real_df.columns):
    ws.write(0, col_idx, col_name)
for row_idx, row in real_df.iterrows():
    for col_idx, col_name in enumerate(real_df.columns):
        val = row[col_name]
        if isinstance(val, (np.int64, np.int32, int)):
            ws.write(row_idx + 1, col_idx, int(val))
        elif isinstance(val, (np.float64, np.float32, float)):
            ws.write(row_idx + 1, col_idx, float(val))
        else:
            ws.write(row_idx + 1, col_idx, str(val))
wb.save(os.path.join(out_dir, "real_legacy.xls"))
print("Saved real_legacy.xls with xlwt directly")

# Differing column name + type mismatch
synth_harm = synth_df.copy()
synth_harm = synth_harm.rename(columns={"age": "customer_age"})
synth_harm["balance"] = synth_harm["balance"].astype(str)
synth_harm.to_csv(os.path.join(out_dir, "synth_harm_needed.csv"), index=False)

# Target variable cardinality mismatch
synth_target_extra = synth_df.copy()
synth_target_extra.loc[0:5, "outcome"] = "maybe"
synth_target_extra.to_csv(os.path.join(out_dir, "synth_target_extra.csv"), index=False)

# Incompatible/blocking: zero common columns
synth_block = pd.DataFrame({
    "col_x": [1, 2, 3],
    "col_y": ["a", "b", "c"]
})
synth_block.to_csv(os.path.join(out_dir, "synth_zero_shared.csv"), index=False)

print("Generated test upload files in:", out_dir)
