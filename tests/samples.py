"""Event messages as the cameras send them. The first four were captured from a Reolink video
doorbell and the gate camera; the visitor one is built to the same shape, since no doorbell press
has been captured yet."""


def alarm_event(status: str, ai_type: str, channel: int = 0) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" ?>\n<body>\n<AlarmEventList version="1.1">\n'
        f'<AlarmEvent version="1.1">\n<channelId>{channel}</channelId>\n<status>{status}</status>\n'
        f"<AItype>{ai_type}</AItype>\n<recording>0</recording>\n<timeStamp>0</timeStamp>\n"
        "</AlarmEvent>\n</AlarmEventList>\n</body>\n"
    )


NOTHING = alarm_event("none", "none")
MOTION = alarm_event("MD", "none")
MOTION_AND_VEHICLE = alarm_event("MD", "vehicle")
PERSON_AND_VEHICLE_WITHOUT_MOTION = alarm_event("none", "people,vehicle")
VISITOR = alarm_event("MD,visitor", "people")
