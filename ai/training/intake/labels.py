"""Label tables. These are training labels, not rules that run in the product.

Not reviewed by a clinician yet. Whoever reviews them only has to read this file.
"""
from __future__ import annotations

DEPARTMENTS = (
    "GENERAL", "CARD", "NEURO", "ENT", "DERM", "OBGYN", "ORTHO",
    "GASTRO", "RESP", "URO", "OPH", "ENDO", "PSYCH",
)

RED_FLAGS = {
    "NONE": "Không có dấu hiệu nguy hiểm",
    "ACUTE_CHEST_PAIN": "Đau ngực cấp cần loại trừ tim mạch",
    "SUDDEN_NEURO_DEFICIT": "Dấu hiệu thần kinh xuất hiện đột ngột",
    "LOSS_OF_CONSCIOUSNESS": "Mất ý thức hoặc bất tỉnh",
    "SEIZURE_ACTIVE": "Co giật",
    "SEVERE_BLEEDING": "Chảy máu nghiêm trọng",
    "GI_BLEEDING": "Nghi xuất huyết tiêu hóa",
    "SEVERE_BREATHING_DIFFICULTY": "Khó thở nghiêm trọng",
    "ANAPHYLAXIS_SIGNS": "Nghi phản vệ",
    "ACUTE_VISION_LOSS": "Giảm hoặc mất thị lực cấp",
    "PREGNANCY_HEAVY_BLEEDING": "Dấu hiệu nguy hiểm trong thai kỳ",
    "SEVERE_TRAUMA": "Chấn thương nghiêm trọng",
    "SUICIDE_RISK": "Nguy cơ tự gây hại",
    "POISONING_OVERDOSE": "Ngộ độc hoặc quá liều",
    "SEVERE_INFECTION": "Nghi nhiễm trùng nặng",
    "ACUTE_SURGICAL_PAIN": "Đau bụng hoặc bìu cấp nghi ngoại khoa",
}

# ICD-10-CM prefix -> department. The longest prefix wins, None drops the visit.
# A pair means (male, female).
ICD10 = {
    "A": "GENERAL", "A0": "GASTRO", "A15": "RESP", "A16": "RESP", "A37": "RESP", "A46": "DERM",
    "A5": ("URO", "OBGYN"), "A60": ("URO", "OBGYN"), "A63": ("URO", "OBGYN"), "A41": None,
    "B": "GENERAL", "B0": "DERM", "B15": "GASTRO", "B16": "GASTRO", "B17": "GASTRO", "B18": "GASTRO", "B19": "GASTRO",
    "B30": "OPH", "B35": "DERM", "B36": "DERM", "B37": "DERM", "B373": "OBGYN", "B85": "DERM", "B86": "DERM", "B88": "DERM",
    "C": None, "D": None, "D50": "GENERAL", "D64": "GENERAL", "D25": "OBGYN",
    "E": "ENDO", "E86": "GENERAL", "E87": "GENERAL",
    "F": "PSYCH", "F10": None, "F11": None, "F19": None, "G": "NEURO",
    "H": "OPH", "H6": "ENT", "H7": "ENT", "H8": "ENT", "H9": "ENT",
    "I": "CARD", "I6": "NEURO",
    "J": "RESP", "J0": "ENT", "J3": "ENT",
    "K": "GASTRO", "K0": "GENERAL", "K1": "ENT",
    "L": "DERM", "M": "ORTHO",
    "N": "URO", "N6": "OBGYN", "N7": "OBGYN", "N8": "OBGYN", "N9": "OBGYN",
    "O": "OBGYN", "P": None, "Q": None,
    "R": "GENERAL", "R00": "CARD", "R01": "CARD", "R03": "CARD", "R04": "ENT", "R042": "RESP", "R05": "RESP", "R06": "RESP",
    "R07": "CARD", "R070": "ENT", "R09": "RESP", "R098": "ENT", "R1": "GASTRO", "R102": ("URO", "OBGYN"),
    "R20": "NEURO", "R21": "DERM", "R22": "DERM", "R23": "DERM", "R25": "NEURO", "R26": "NEURO", "R27": "NEURO", "R29": "NEURO",
    "R3": "URO", "R40": None, "R41": "NEURO", "R42": "NEURO", "R44": "PSYCH", "R45": "PSYCH", "R46": "PSYCH", "R47": "NEURO", "R49": "ENT",
    "R51": "NEURO", "R55": "CARD", "R56": "NEURO", "R57": None, "R60": "CARD", "R61": "ENDO", "R65": None, "R73": "ENDO", "R99": None,
    "S": "ORTHO", "S05": "OPH", "S06": "NEURO",
    "T": None, "T14": "ORTHO", "T15": "OPH", "T16": "ENT", "T17": "ENT", "T18": "GASTRO", "T2": "DERM", "T3": "DERM", "T78": "DERM",
    "Z": "GENERAL", "Z32": "OBGYN", "Z33": "OBGYN", "Z34": "OBGYN", "Z3A": "OBGYN", "Z47": "ORTHO", "Z53": None,
}

# Diseases of the two symptom sets. Text never contains the disease name.
DISEASES = {
    "CARD": "angina; aortic valve disease; heart block; heart failure; hypertensive heart disease; ischemic heart disease; mitral valve disease; paroxysmal ventricular tachycardia; pulmonary hypertension; sinus bradycardia; thrombophlebitis; lymphedema; hypertension; varicose veins",
    "NEURO": "bell palsy; benign paroxysmal positional vertical (bppv); brachial neuritis; concussion; hemiplegia; diabetic peripheral neuropathy; mononeuritis; multiple sclerosis; neuralgia; parkinson disease; peripheral nerve disorder; transient ischemic attack; migraine; complex regional pain syndrome",
    "ENT": "acute otitis media; acute sinusitis; chronic otitis media; chronic sinusitis; conductive hearing loss; deviated nasal septum; ear drum damage; ear wax impaction; eustachian tube dysfunction (ear disorder); herpangina; labyrinthitis; laryngitis; nose disorder; oral mucosal lesion; oral thrush (yeast infection); otitis externa (swimmer's ear); otitis media; seasonal allergies (hay fever); sensorineural hearing loss; sialoadenitis; strep throat; tonsillitis; common cold; obstructive sleep apnea (osa)",
    "DERM": "acne; actinic keratosis; atrophic skin condition; callus; contact dermatitis; dermatitis due to sun exposure; diaper rash; eczema; fungal infection of the hair; fungal infection of the skin; hemangioma; impetigo; insect bite; itching of unknown cause; lipoma; molluscum contagiosum; onychomycosis; paronychia; psoriasis; pyogenic skin infection; rosacea; sebaceous cyst; seborrheic dermatitis; seborrheic keratosis; skin cancer; skin disorder; skin pigmentation disorder; skin polyp; viral exanthem; viral warts; ingrown toe nail; chicken pox; fungal infection; drug reaction",
    "OBGYN": "benign vaginal discharge (leukorrhea); breast infection (mastitis); hyperemesis gravidarum; idiopathic absence of menstruation; idiopathic excessive menstruation; idiopathic irregular menstrual cycle; idiopathic painful menstruation; ovarian cyst; pelvic inflammatory disease; pelvic organ prolapse; problem during pregnancy; threatened pregnancy; uterine fibroids; vaginal cyst; vaginal yeast infection; vaginitis; vulvodynia",
    "ORTHO": "ankylosing spondylitis; arthritis of the hip; bursitis; carpal tunnel syndrome; chronic back pain; degenerative disc disease; fibromyalgia; fracture of the arm; fracture of the leg; fracture of the rib; ganglion cyst; gout; herniated disk; injury to the arm; injury to the leg; injury to the shoulder; joint effusion; muscle spasm; osteoarthritis; rheumatoid arthritis; sciatica; spinal stenosis; spondylitis; spondylolisthesis; spondylosis; sprain or strain; tendinitis; arthritis; cervical spondylosis",
    "GASTRO": "abdominal hernia; cholecystitis; choledocholithiasis; chronic constipation; diverticulitis; diverticulosis; esophagitis; gallstone; gastritis; gastroduodenal ulcer; gastroesophageal reflux disease (gerd); hemorrhoids; hiatal hernia; indigestion; infectious gastroenteritis; inguinal hernia; irritable bowel syndrome; liver disease; noninfectious gastroenteritis; rectal disorder; dimorphic hemorrhoids; jaundice; gastroesophageal reflux disease; peptic ulcer disease",
    "RESP": "acute bronchiolitis; acute bronchitis; acute bronchospasm; asthma; chronic obstructive pulmonary disease (copd); croup; flu; interstitial lung disease; pleural effusion; pneumonia; pulmonary congestion; bronchial asthma",
    "URO": "acute kidney injury; balanitis; benign prostatic hyperplasia (bph); bladder disorder; cystitis; epididymitis; erectile dysfunction; kidney stone; prostatitis; pyelonephritis; temporary or benign blood in urine; urethritis; urge incontinence; urinary tract infection; urinary tract obstruction; varicocele of the testicles",
    "OPH": "blepharitis; cataract; chalazion; chronic glaucoma; conjunctivitis; conjunctivitis due to allergy; conjunctivitis due to virus; cornea infection; corneal abrasion; corneal disorder; diabetic retinopathy; dry eye of unknown cause; eye alignment disorder; glaucoma; iridocyclitis; macular degeneration; myopia; stye",
    "ENDO": "hypoglycemia; diabetes",
    "PSYCH": "acute stress reaction; adjustment reaction; anxiety; attention deficit hyperactivity disorder (adhd); autism; bipolar disorder; conduct disorder; depression; dysthymic disorder; eating disorder; neurosis; obsessive compulsive disorder (ocd); oppositional disorder; panic disorder; personality disorder; post-traumatic stress disorder (ptsd); postpartum depression; psychotic disorder; schizophrenia; social phobia",
    "GENERAL": "iron deficiency anemia; lymphadenitis; smoking or tobacco addiction; chronic pain disord
