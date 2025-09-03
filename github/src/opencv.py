import cv2

cap = cv2.VideoCapture(2)  # /dev/video0

if not cap.isOpened():
    print("카메라 열기 실패")
    exit()

while True:
    ret, frame = cap.read()
    if not ret:
        break

    cv2.imshow('USB Camera', frame)
    if cv2.waitKey(1) & 0xFF == 27:  # ESC 누르면 종료
        break

cap.release()
cv2.destroyAllWindows()
