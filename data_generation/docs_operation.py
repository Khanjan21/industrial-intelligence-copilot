"""Machine-specific operating instructions (section 5 of each equipment manual).

Written in plain language for operators: what to check before starting, how to start,
what to watch while running, how to stop, and when to stop the machine immediately.
"""

OPERATION = {
    "FFS": [
        ("5.1 Before you start", [
            "Check that the line clearance is signed and the previous product and labels are removed.",
            "Check that the sealing jaws are clean and the PTFE tape is not torn.",
            "Check that the air pressure gauge reads 6 bar.",
            "Check that the laminate roll matches the product and is released by QA.",
            "Check that the product hopper is filled with the correct, released product.",
        ]),
        ("5.2 Starting the machine", [
            "Turn the main switch ON and wait for the HMI to start.",
            "Select the approved product recipe on the HMI. The sealing temperatures load automatically.",
            "Switch on the jaw heaters and wait about 15 minutes until the HMI shows the jaws at setpoint (for ORS 21 g: 165 C horizontal, 160 C vertical).",
            "Thread the film through the forming collar and press JOG to make 5 empty sachets.",
            "Check the empty sachets: seals must be complete, flat and not burnt; the print must be centred.",
            "Start the product dosing and run 20 sachets. Give them to IPQC for weight and leak test.",
            "Start normal production only after IPQC approves the first sachets.",
        ]),
        ("5.3 While the machine is running", [
            "Normal speed is 60 sachets per minute. Do not run above 70 sachets per minute.",
            "Every 30 minutes check 10 sachets for seal quality, print and weight.",
            "IPQC does a leak test every 2 hours and after every stoppage longer than 30 minutes.",
            "Listen to the machine. Unusual noise or vibration must be reported to maintenance at once.",
            "Keep the area around the jaws free of powder.",
        ]),
        ("5.4 Stopping the machine", [
            "Stop the product dosing and let the machine use up the remaining product.",
            "Press STOP on the HMI.",
            "Switch off the jaw heaters. Do not touch the jaws for at least 20 minutes.",
            "Remove the remaining film and product, then clean the machine as per the cleaning SOP.",
            "Fill in the machine logbook and the batch record.",
        ]),
        ("5.5 Stop the machine immediately and call maintenance if", [
            "Sachets are open, leaking or burnt.",
            "The machine makes unusual noise, vibrates strongly or smells of burning.",
            "The sealing temperature on the HMI changes by more than 5 C from the setpoint.",
            "Any guard or safety interlock is not working.",
        ]),
    ],
    "BLS": [
        ("5.1 Before you start", [
            "Check that the line clearance is signed and the correct format parts (forming and sealing tools) are fitted.",
            "Check that the PVC/foil rolls match the product and are released by QA.",
            "Check that the feeder track and brushes are clean.",
            "Check that the air pressure gauge reads 6 bar.",
        ]),
        ("5.2 Starting the machine", [
            "Turn the main switch ON and select the approved product recipe on the HMI.",
            "Switch on the forming and sealing heaters and wait until they reach setpoint (sealing roller 180 to 220 C, depending on the foil).",
            "Thread the PVC and foil and press JOG to make 3 empty blisters.",
            "Check that the pockets are fully formed and the seal is complete.",
            "Fill the feeder with tablets or capsules and run 10 blisters.",
            "Give the first blisters to IPQC for visual check and leak test. Start production only after approval.",
        ]),
        ("5.3 While the machine is running", [
            "Normal speed is up to 120 blisters per minute.",
            "Watch the reject bin. Empty pockets and broken tablets must be rejected automatically.",
            "Every 30 minutes check blisters for empty pockets, seal quality and batch printing.",
            "Clear jams only after pressing STOP. Never put your hands into the feeder while it is running.",
        ]),
        ("5.4 Stopping the machine", [
            "Stop the feeder and run out the remaining blisters.",
            "Press STOP on the HMI and switch off the heaters.",
            "Remove remaining tablets, PVC and foil. Clean the feeder and track as per the cleaning SOP.",
            "Fill in the machine logbook and the batch record.",
        ]),
        ("5.5 Stop the machine immediately and call maintenance if", [
            "Many blisters have empty pockets, weak seals or wrong printing.",
            "The machine jams again and again.",
            "There is oil leaking from the gearbox, or an unusual noise.",
        ]),
    ],
    "CTN": [
        ("5.1 Before you start", [
            "Check that the line clearance is signed and only the current product's cartons and leaflets are at the machine.",
            "Check that the carton and leaflet versions match the batch record.",
            "Check that the air pressure gauge reads 6 bar.",
        ]),
        ("5.2 Starting the machine", [
            "Turn the main switch ON and select the approved product recipe on the HMI.",
            "Fill the carton magazine and the leaflet feeder.",
            "Press JOG and make 5 cartons. Check that each carton has the blisters and one leaflet, and is closed properly.",
            "Test the reject system: put one carton without a leaflet and check that it is rejected.",
            "Start production after IPQC approval.",
        ]),
        ("5.3 While the machine is running", [
            "Normal speed is up to 150 cartons per minute.",
            "Keep the carton magazine and leaflet feeder filled so the machine does not stop.",
            "Every 30 minutes open one carton and check the contents and the leaflet.",
        ]),
        ("5.4 Stopping the machine", [
            "Stop the infeed and run out the remaining cartons.",
            "Press STOP. Remove all cartons and leaflets and return them as per reconciliation.",
            "Clean the machine and fill in the logbook.",
        ]),
        ("5.5 Stop the machine immediately and call maintenance if", [
            "Cartons go out without leaflets or the reject system does not work.",
            "Cartons are jamming or being crushed.",
        ]),
    ],
    "TPR": [
        ("5.1 Before you start", [
            "Check that the line clearance is signed and the correct punches and dies are fitted for the product.",
            "Check that the punches were inspected and recorded in the punch usage log.",
            "Check that the blend is released by QA and the hopper is clean.",
        ]),
        ("5.2 Starting the machine", [
            "Turn the main switch ON and select the approved product recipe on the HMI.",
            "Fill the hopper with the blend.",
            "Run the turret slowly and adjust fill depth and compression force to reach the target tablet weight.",
            "Check 10 tablets for weight, thickness, hardness and appearance.",
            "Start production after IPQC approval.",
        ]),
        ("5.3 While the machine is running", [
            "Maximum output is 270,000 tablets per hour; run at the speed in the product recipe.",
            "Every 15 minutes check the weight of 10 tablets. Every hour check hardness and thickness.",
            "Watch for capping, sticking or chipped tablets. Report them to the supervisor.",
            "Keep the hopper level steady so the tablet weight stays constant.",
        ]),
        ("5.4 Stopping the machine", [
            "Stop the feed and let the machine run empty.",
            "Press STOP on the HMI.",
            "Remove the punches and dies after the campaign, clean them and record them in the punch usage log.",
            "Clean the machine and fill in the logbook.",
        ]),
        ("5.5 Stop the machine immediately and call maintenance if", [
            "Tablet weight goes outside the limits and cannot be corrected.",
            "There is unusual noise, vibration or a burning smell.",
            "A punch is stuck or broken.",
        ]),
    ],
    "CPF": [
        ("5.1 Before you start", [
            "Check that the line clearance is signed and the correct change parts for the capsule size are fitted.",
            "Check that the empty capsules and the powder are released by QA.",
            "Check that the vacuum gauge reads 0.6 bar.",
        ]),
        ("5.2 Starting the machine", [
            "Turn the main switch ON and select the approved product recipe on the HMI.",
            "Fill the capsule hopper and the powder hopper.",
            "Run 20 capsules slowly and check their filled weight and that they are closed properly.",
            "Start production after IPQC approval.",
        ]),
        ("5.3 While the machine is running", [
            "Maximum output is 36,000 capsules per hour.",
            "Every 15 minutes check the weight of 10 capsules.",
            "Watch for dented, split or open capsules.",
            "Keep both hoppers filled.",
        ]),
        ("5.4 Stopping the machine", [
            "Stop the capsule and powder feed and let the machine run empty.",
            "Press STOP on the HMI.",
            "Remove the remaining powder and capsules, clean the dosing disc and fill in the logbook.",
        ]),
        ("5.5 Stop the machine immediately and call maintenance if", [
            "Capsule weight goes outside the limits.",
            "Many capsules are split, dented or not closed.",
            "The vacuum drops or the machine makes unusual noise.",
        ]),
    ],
    "CMP": [
        ("5.1 Before you start", [
            "Check that the air intake filter is clean and the condensate drain is working.",
            "Check that the outlet valve to the plant air line is open.",
        ]),
        ("5.2 Starting the compressor", [
            "Turn the main switch ON and press START on the controller.",
            "The compressor builds pressure to 7.5 bar and then runs automatically.",
            "Check that there are no alarms on the controller.",
        ]),
        ("5.3 While the compressor is running", [
            "Check the delivery pressure once per shift; it should be 7.5 bar.",
            "Check that the air dryer is running and the condensate drains regularly.",
            "Record pressure and running hours in the utility logbook every shift.",
        ]),
        ("5.4 Stopping the compressor", [
            "Inform production before stopping, because packaging machines need compressed air.",
            "Press STOP on the controller and wait for the unload cycle to finish before switching off.",
        ]),
        ("5.5 Stop the compressor immediately and call maintenance if", [
            "There is a high temperature alarm or the compressor trips again and again.",
            "There is unusual noise or vibration.",
        ]),
    ],
}


def operation_section(code: str) -> dict:
    blocks = []
    for heading, steps in OPERATION.get(code, OPERATION["FFS"]):
        blocks += [("h2", heading), ("steps", steps)]
    blocks.append(("note", "Only trained and authorised operators may run this machine. Follow the product setting "
                           "sheet and the batch record for product-specific settings."))
    return dict(heading="5. Operation", blocks=blocks)
