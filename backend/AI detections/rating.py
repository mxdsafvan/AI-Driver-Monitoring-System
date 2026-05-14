# ===================== IMPORTS =====================
import os
import cv2
import time
import math
import threading
import contextlib
import logging
import numpy as np
import mediapipe as mp
import pygame
import smtplib
import sys
import django
from django.conf import settings

# ===================== DJANGO SETUP =====================
# Add project root to sys.path
sys.path.append(r'C:\Users\SAFVAN\Desktop\project\backend')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from app.models import Drivers, Incidents
from django.core.files.base import ContentFile

from collections import deque
from email.message import EmailMessage
from deepface import DeepFace
from scipy.spatial.distance import cosine
from ultralytics import YOLO
from keras.models import load_model
from playsound import playsound

# ===================== BASIC SETUP =====================
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
logging.getLogger('absl').setLevel(logging.ERROR)

with contextlib.redirect_stdout(None):
    pygame.init()
    pygame.mixer.init()

# ===================== PATHS =====================
KNOWN_FACES_PATH = r"C:\Users\SAFVAN\Desktop\AI detections\Drivers"
BEEP_PATH = r"C:\Users\SAFVAN\Desktop\project\backend\AI detections\alertion\BEEP.wav"
EMOTION_MODEL_PATH = "fer2013_mini_XCEPTION.102-0.66.hdf5"

# Remove local capture dir usage for DB saving, but keep for local backup if needed?
# actually we will save directly to media/captures via Django model, but let's keep the file generation logic simple
# We will construct the file in memory or read it back

# Detection types
DETECTION_TYPES = ["unknown", "drowsy", "phone", "no_seatbelt","emotion_angry", "emotion_sad", "emotion_fear"]

# ===================== MODELS =====================
face_mesh = mp.solutions.face_mesh.FaceMesh(
    max_num_faces=1, refine_landmarks=True,
    min_detection_confidence=0.5, min_tracking_confidence=0.5
)

phone_model = YOLO("yolov8n.pt")
seatbelt_model = YOLO("best.pt")
emotion_model = load_model(EMOTION_MODEL_PATH, compile=False)

face_cascade = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
)

# ===================== CONSTANTS =====================
FACE_THRESHOLD = 0.35
EAR_THRESHOLD = 0.25
DROWSY_DURATION = 3

COOLDOWN_10MIN = 600
EMAIL_COOLDOWN = 20

PERSON_ID = 0
CELL_PHONE_ID = 67
SEATBELT_CLASSES = ["seatbelt", "no_seatbelt"]

lefteye = [362, 385, 387, 263, 373, 380]
righteye = [33, 160, 158, 133, 153, 144]

emotion_labels = ['Angry', 'Disgust', 'Fear', 'Happy', 'Sad', 'Surprise', 'Neutral']
emotion_audio = {
    "Angry": r"C:\Users\SAFVAN\Desktop\project\backend\AI detections\emotion alerts\angry.wav",
    "Sad": r"C:\Users\SAFVAN\Desktop\project\backend\AI detections\emotion alerts\sad.wav",
    "Fear": r"C:\Users\SAFVAN\Desktop\project\backend\AI detections\emotion alerts\fear.wav"
}

RATING_PENALTIES = {
    "drowsy": 10,
    "phone": 8,
    "no_seatbelt": 1,
    "emotion_angry": 5,
    "emotion_sad": 3,
    "emotion_fear": 4
}


# ===================== GLOBAL STATES =====================
alarm_drowsy = False
last_email_time = 0
drowsy_start = None

last_capture_time = {dtype: {} for dtype in DETECTION_TYPES}  # per driver

last_emotion_capture = {}

last_recovery_time = {}
last_incident_time = {}


beep_sound = pygame.mixer.Sound(BEEP_PATH)



# ===================== DRIVER RATINGS =====================
# driver_ratings = {}   # { driver_name : rating } # NO LONGER USED LOCAL DICT
last_rating_penalty = {}  # cooldown for penalties
RATING_COOLDOWN = 600  # 10 min
MAX_RATING = 100
MIN_RATING = 0


# ===================== UTIL FUNCTIONS =====================
def euclidean(p1, p2):
    return math.sqrt((p1.x - p2.x)**2 + (p1.y - p2.y)**2)

def ear_calc(lm, idx):
    a = euclidean(lm[idx[1]], lm[idx[5]])
    b = euclidean(lm[idx[2]], lm[idx[4]])
    c = euclidean(lm[idx[0]], lm[idx[3]])
    return (a + b) / (2.0 * c)

def save_img_and_incident(frame, driver_name, detection_type):
    ts = time.strftime("%Y%m%d_%H%M%S")
    driver_name_safe = driver_name or "unknown"
    
    # Text overlay
    img = frame.copy()
    cv2.putText(img, f"{detection_type.upper()} | {driver_name_safe} | {ts}",
                (10,30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0,0,255), 2)
    
    # Convert to bytes for Django ImageField
    _, img_encoded = cv2.imencode('.jpg', img)
    content_file = ContentFile(img_encoded.tobytes(), name=f"{detection_type}_{ts}.jpg")

    print(f"[CAPTURED] {detection_type} for {driver_name_safe}")
    
    incident = None
    # Save to DB
    try:
        if driver_name:
            driver_obj = Drivers.objects.get(driver_name=driver_name)
            incident = Incidents(
                driver=driver_obj,
                incident_type=detection_type,
                image=content_file,
                severity="High" if detection_type in ["drowsy", "phone"] else "Medium"
            )
            incident.save()
            print("[DB] Incident saved")
        else:
            # Save unknown driver incidents without a driver reference
            incident = Incidents(
                driver=None,
                incident_type=detection_type,
                image=content_file,
                severity="High"
            )
            incident.save()
            print("[DB] Unknown driver incident saved")
    except Drivers.DoesNotExist:
        print(f"[DB] Driver {driver_name} not found in DB. Please register this driver or ensure the name matches the folder name.")
    except Exception as e:
        print(f"[DB] Error saving incident: {e}")

    return incident

def update_driver_rating(driver_name, event_type, current_time):
    if not driver_name:
        return  # unknown → ignore

    key = (driver_name, event_type)
    last_time = last_rating_penalty.get(key, 0)

    if current_time - last_time > RATING_COOLDOWN:
        try:
            driver = Drivers.objects.get(driver_name=driver_name)
            penalty = RATING_PENALTIES.get(event_type, 0)
            
            new_rating = max(MIN_RATING, driver.rating - penalty)
            driver.rating = new_rating
            
            if new_rating < 10:
                print(f"[ALERT] {driver_name}'s rating dropped to {new_rating}. Auto-deleting driver.")
                driver.delete()
                return new_rating
                
            driver.save()
            
            last_rating_penalty[key] = current_time
            last_incident_time[driver_name] = current_time
            print(f"[RATING] {driver_name} -{penalty} ({event_type}) → {new_rating}")
            
            return new_rating
        except Drivers.DoesNotExist:
            print(f"[RATING] Driver {driver_name} not found")
            return None
        except Exception as e:
            print(f"[RATING] Error updating rating: {e}")
            return None

    return None # No change

# ===================== EMAIL =====================
def send_email():
    msg = EmailMessage()
    msg['Subject'] = "Drowsiness Alert"
    msg['From'] = "muhammedsafvantn@gmail.com"
    msg['To'] = "muhammedsafvanta@gmail.com"
    msg.set_content("Drowsiness detected!")

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
            smtp.login("muhammedsafvantn@gmail.com", "lxzacnkdjgbwatts")
            smtp.send_message(msg)
    except:
        pass

# ===================== LOAD KNOWN FACES =====================
known_embeddings, known_names = [], []

if os.path.exists(KNOWN_FACES_PATH):
    for person in os.listdir(KNOWN_FACES_PATH):
        for img in os.listdir(os.path.join(KNOWN_FACES_PATH, person)):
            try:
                emb = DeepFace.represent(
                    img_path=os.path.join(KNOWN_FACES_PATH, person, img),
                    model_name="Facenet", enforce_detection=False
                )[0]["embedding"]
                known_embeddings.append(emb)
                known_names.append(person)
            except:
                pass
else:
    print(f"Warning: {KNOWN_FACES_PATH} does not exist")

def check_face(face):
    if not known_embeddings:
        return False, None
    rep = DeepFace.represent(face, model_name="Facenet", enforce_detection=False)
    if not rep:
        return False, None
    emb = rep[0]["embedding"]
    dists = [cosine(emb, k) for k in known_embeddings]
    idx = np.argmin(dists)
    return (dists[idx] < FACE_THRESHOLD), (known_names[idx] if dists[idx] < FACE_THRESHOLD else None)

# ===================== CAMERA =====================
cap = cv2.VideoCapture(0)
print("🚗 Driver Safety System Started")

last_emotion_alert = {}

while True:
    ret, frame = cap.read()
    if not ret:
        break

    current_time = time.time()

    # ================= FACE + DROWSINESS =================
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    result = face_mesh.process(rgb)

    driver_name = None
    rating_display = "N/A"

    if result.multi_face_landmarks:
        lm = result.multi_face_landmarks[0]
        h, w, _ = frame.shape
        xs = [int(p.x*w) for p in lm.landmark]
        ys = [int(p.y*h) for p in lm.landmark]
        x1, x2 = max(min(xs)-10,0), min(max(xs)+10,w)
        y1, y2 = max(min(ys)-10,0), min(max(ys)+10,h)

        face_img = frame[y1:y2, x1:x2]
        
        try:
            if face_img.size > 0:
                known, name = check_face(face_img)
                driver_name = name
        except Exception as e:
            print(e)
            known = False

        if not known:
            last_time = last_capture_time["unknown"].get(driver_name, 0)
            if current_time - last_time > COOLDOWN_10MIN:
                save_img_and_incident(frame, driver_name, "unknown")
                last_capture_time["unknown"][driver_name] = current_time

        if known:
            # Score Recovery Check
            if driver_name not in last_recovery_time:
                last_recovery_time[driver_name] = current_time
            if driver_name not in last_incident_time:
                last_incident_time[driver_name] = current_time
                
            if current_time - last_incident_time[driver_name] > 60 and current_time - last_recovery_time[driver_name] > 60:
                try:
                    driver_obj = Drivers.objects.get(driver_name=driver_name)
                    if driver_obj.rating < 100:
                        driver_obj.rating = min(100, driver_obj.rating + 1)
                        driver_obj.save()
                        print(f"🌟 [RECOVERY] {driver_name} drove safely for 1 min. Rating +1 -> {driver_obj.rating}")
                except Exception as e:
                    pass
                last_recovery_time[driver_name] = current_time

            # Fetch current rating for display
            try:
                driver_obj = Drivers.objects.get(driver_name=driver_name)
                rating_display = driver_obj.rating
            except:
                pass

            ear = (ear_calc(lm.landmark, lefteye)+ear_calc(lm.landmark, righteye))/2
            if ear < EAR_THRESHOLD:
                drowsy_start = drowsy_start or current_time

                if current_time - drowsy_start > DROWSY_DURATION:
                    if not alarm_drowsy:
                        beep_sound.play()
                        alarm_drowsy = True

                    last_time = last_capture_time["drowsy"].get(driver_name, 0)
                    if current_time - last_time > COOLDOWN_10MIN:
                        save_img_and_incident(frame, driver_name, "drowsy")
                        last_capture_time["drowsy"][driver_name] = current_time
                        update_driver_rating(driver_name, "drowsy", current_time)


                    if current_time - last_email_time > EMAIL_COOLDOWN:
                        threading.Thread(target=send_email).start()
                        last_email_time = current_time
            else:
                drowsy_start=None
                alarm_drowsy=False

    # ================= PHONE =================
    res = phone_model(frame, conf=0.4)[0].boxes.data.cpu().numpy()
    phones = [(x1, y1, x2, y2) for x1, y1, x2, y2, _, cls in res if int(cls) == CELL_PHONE_ID]

    if phones:
        beep_sound.play()
        last_time = last_capture_time["phone"].get(driver_name, 0)
        if current_time - last_time > COOLDOWN_10MIN:
            save_img_and_incident(frame, driver_name, "phone")
            last_capture_time["phone"][driver_name] = current_time
            update_driver_rating(driver_name, "phone", current_time)



    # ================= SEATBELT =================
    sb = seatbelt_model(frame)[0]
    if all(SEATBELT_CLASSES[int(b.cls[0])]=="no_seatbelt" for b in sb.boxes):
        last_time = last_capture_time["no_seatbelt"].get(driver_name, 0)
        if current_time - last_time > COOLDOWN_10MIN:
            save_img_and_incident(frame, driver_name, "no_seatbelt")
            last_capture_time["no_seatbelt"][driver_name] = current_time
            update_driver_rating(driver_name, "no_seatbelt", current_time)


    # ================= EMOTION =================
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(gray, 1.3, 5)

    for (x, y, w, h) in faces:
        try:
            roi = cv2.resize(gray[y:y+h, x:x+w], (64, 64)) / 255.0
            roi = roi.reshape(1, 64, 64, 1)

            preds = emotion_model.predict(roi, verbose=0)[0]
            emo = emotion_labels[np.argmax(preds)]
            conf = preds.max()

            if emo in emotion_audio and conf > 0.8:
                # Play sound (existing behavior)
                last_time = last_emotion_alert.get(emo, 0)
                if current_time - last_time > 10:
                    playsound(emotion_audio[emo])
                    last_emotion_alert[emo] = current_time

                # ================= SAVE IMAGE =================
                emotion_key = f"emotion_{emo.lower()}"
                last_cap = last_emotion_capture.get((driver_name, emo), 0)

                if current_time - last_cap > COOLDOWN_10MIN:
                    save_img_and_incident(frame, driver_name, emotion_key)
                    last_emotion_capture[(driver_name, emo)] = current_time
                    update_driver_rating(driver_name, emotion_key, current_time)
        except Exception as e:
            pass



    if driver_name and rating_display != "N/A":
        cv2.putText(
            frame,
            f"Rating: {rating_display}",
            (10, 70),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.9,
            (0, 255, 0) if rating_display > 70 else (0, 0, 255),
            2
        )

    cv2.imshow("Driver Safety System", frame)
    if cv2.waitKey(1)&0xFF==ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
