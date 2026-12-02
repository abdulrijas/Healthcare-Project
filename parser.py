from datetime import datetime, timezone
from zoneinfo import ZoneInfo


sender_timezones = {
    "HOSPITAL": "Asia/Kolkata"
}


#splitting segments
def split_segments(raw_message):
    raw_message = raw_message.replace("\r\n", "\r")
    raw_message = raw_message.replace("\n", "\r")

    segments = [
        line for line in raw_message.split("\r")
        if line.strip()
    ]

    return segments

#splitting fields
def get_field(segment, field_number):
    fields = segment.split("|")

    if field_number >= len(fields):
        return ""

    return fields[field_number]

#splitting components
def get_component(field, component_number):
    components = field.split("^")

    if len(components) < component_number:
        return ""

    return components[component_number - 1]

def format_hl7_date(date_value):
    if not date_value:
        return ""

    try:
        parsed_date = datetime.strptime(date_value, "%Y%m%d")
        return parsed_date.strftime("%Y-%m-%d")

    except ValueError:
        raise ValueError("Invalid patient birth date format")

#making python dictonary
def parse_patient(pid_segment):
    patient_id = get_field(pid_segment, 3)
    patient_name = get_field(pid_segment, 5)
    birth_date = get_field(pid_segment, 7)

    formatted_birth_date = format_hl7_date(birth_date)

    patient_identifier = get_component(
    get_field(pid_segment, 3), 1
    )

    identifier_system = get_component(
        get_field(pid_segment, 3), 4
    )

    identifier_type = get_component(
        get_field(pid_segment, 3), 5
    )
    
    patient = {
        "patient_id": patient_identifier,
        "identifier_system": identifier_system,
        "identifier_type": identifier_type,
        "family_name": get_component(patient_name, 1),
        "given_name": get_component(patient_name, 2),
        "birth_date": formatted_birth_date
    }

    return patient


#getting MSH field
def get_msh_field(segment, field_number):
    fields = segment.split("|")

    if field_number == 1:
        return "|"

    return fields[field_number - 1]

#MSH parsing
def parse_msh(msh_segment):
    sending_application = get_msh_field(msh_segment, 3)
    message_type = get_msh_field(msh_segment, 9)
    control_id = get_msh_field(msh_segment, 10)

    message_type_code = get_component(message_type, 1)
    trigger_event = get_component(message_type, 2)

    msh_data = {
        "sending_application": sending_application,
        "message_type": message_type_code,
        "trigger_event": trigger_event,
        "control_id": control_id
    }

    return msh_data


#parsing
def parse_hl7(raw_message):
    segments = split_segments(raw_message)
    unknown_segments = []

    msh_segment = None
    pid_segment = None
    pv1_segment = None

    for segment in segments:
        if segment.startswith("MSH|"):
            msh_segment = segment

        elif segment.startswith("PID|"):
            pid_segment = segment

        elif segment.startswith("PV1|"):
            pv1_segment = segment

        else:
            segment_name = segment.split("|", 1)[0]

            known_segments = ["MSH", "EVN", "PID", "PV1"]

            if segment_name not in known_segments:
                unknown_segments.append(segment)        

    if msh_segment is None:
        raise ValueError("MSH segment is missing")

    if pid_segment is None:
        raise ValueError("PID segment is missing")

    msh_data = parse_msh(msh_segment)

    # Validate message type and event
    supported_events = ["A01", "A02", "A03", "A08"]

    if msh_data["message_type"] != "ADT":
        raise ValueError("Unsupported message type")

    if msh_data["trigger_event"] not in supported_events:
        raise ValueError("Unsupported ADT event")

    if not msh_data["control_id"]:
        raise ValueError("Message control ID is missing")

    # Parse patient and encounter
    patient_data = parse_patient(pid_segment)

    if not patient_data["patient_id"]:
        raise ValueError("Patient ID is missing")

    if not patient_data["family_name"]:
        raise ValueError("Patient family name is missing")

    if not patient_data["given_name"]:
        raise ValueError("Patient given name is missing")

    if not patient_data["birth_date"]:
        raise ValueError("Patient birth date is missing")

    # Check whether PV1 segment exists
    if pv1_segment is None:
        raise ValueError("PV1 segment is missing")

    sender_application = msh_data["sending_application"]

    sender_timezone = sender_timezones.get(sender_application)

    if sender_timezone is None:
        raise ValueError("Timezone is not configured for sending application")

    encounter_data = parse_pv1(pv1_segment, sender_timezone)

    event = msh_data["trigger_event"]

    status_mapping = {
        "A01": "in-progress",
        "A02": "in-progress",
        "A03": "finished",
        "A08": "in-progress"
    }

    encounter_data["status"] = status_mapping[event]

    parsed_message = {
        "message": msh_data,
        "patient": patient_data,
        "encounter": encounter_data,
        "unknown_segments": unknown_segments
    }

    return parsed_message

#date and time formatting
def format_hl7_datetime(value):
    if not value:
        return ""

    parsed_datetime = datetime.strptime(value, "%Y%m%d%H%M%S")

    return parsed_datetime.strftime("%Y-%m-%dT%H:%M:%S")

#conversion to UTC
def convert_hl7_to_utc(value, sender_timezone):
    if not value:
        return ""

    try:
        # Try parsing timestamp with explicit timezone offset
        parsed_datetime = datetime.strptime(
            value, "%Y%m%d%H%M%S%z"
        )

    except ValueError:
        try:
            # If no offset is present, use sender's configured timezone
            parsed_datetime = datetime.strptime(
                value, "%Y%m%d%H%M%S"
            )

            parsed_datetime = parsed_datetime.replace(
                tzinfo=ZoneInfo(sender_timezone)
            )

        except ValueError:
            raise ValueError("Invalid HL7 timestamp format")

    utc_datetime = parsed_datetime.astimezone(timezone.utc)

    return utc_datetime.strftime("%Y-%m-%dT%H:%M:%S")


#patient class extract
def parse_pv1(pv1_segment, sender_timezone):
    patient_class = get_field(pv1_segment, 2)
    location = get_field(pv1_segment, 3)

    if patient_class == "I":
        patient_class = "IMP"
    elif patient_class == "O":
        patient_class = "AMB"

    location_components = location.split("^")

    encounter = {
        "patient_class": patient_class,
        "location": {
            "ward": location_components[0],
            "room": location_components[1] if len(location_components) > 1 else "",
            "bed": location_components[2] if len(location_components) > 2 else ""
        },
        "start": convert_hl7_to_utc(get_field(pv1_segment, 44), sender_timezone),
        "end": convert_hl7_to_utc(get_field(pv1_segment, 45), sender_timezone),
    }

    return encounter



if __name__ == "__main__":
    with open("samples/adt_a01.hl7", encoding="utf-8") as file:
        message = file.read()

    segments = split_segments(message)

    result = parse_hl7(message)
    print(result)