// VALHOLO kinematic optical bench — parametric (mm).
// Design target: compact ~60 mm optical axis. VERIFY against the actual
// SLM / lens / beamsplitter dimensions before printing: printed PETG-CF
// alone will not hold sub-micron alignment across temperature; the
// kinematic seats below locate commercial mounts, they do not replace
// them. See documentation/HARDWARE.md for tolerances and the BOM.
$fn = 48;

// --- parameters (edit to your components) ---
rail_length     = 300;   // 2020 extrusion
rail_size       = 20;
axis_height     = 60;    // optical axis above rail top (design target)
slm_w           = 90;    // SLM housing width
slm_h           = 70;
phone_w         = 78;    // smartphone cradle inner width
phone_t         = 10;
plate_t         = 6;
kinematic_ball_d = 9.525; // 3/8" tooling balls, commercial
magnet_d        = 10;

module rail() {
    // 2020 extrusion with T-slot suggestion (print as jig, use real extrusion)
    difference() {
        cube([rail_length, rail_size, rail_size]);
        translate([-1, rail_size/2 - 3, rail_size - 5]) cube([rail_length + 2, 6, 6]);
    }
}

module kinematic_plate(w = 60, d = 60) {
    // three-ball kinematic seat plate: cone / vee / flat
    difference() {
        cube([w, d, plate_t]);
        // cone seat
        translate([12, 12, plate_t]) cylinder(h = 4, r1 = 1, r2 = kinematic_ball_d/2);
        // vee seat
        translate([w - 12, 12, plate_t - 2]) rotate([0, 0, 0])
            cube([kinematic_ball_d, 4, 4], center = true);
        // flat seat
        translate([w/2, d - 12, plate_t - 1]) cylinder(h = 2, r = kinematic_ball_d/2);
        // magnet pockets (preload)
        for (p = [[12, d - 12], [w - 12, d - 12]])
            translate([p[0], p[1], -1]) cylinder(h = plate_t, r = magnet_d/2);
    }
}

module upright(h, w = 50) {
    // slotted upright so component centre lands on axis_height
    difference() {
        cube([plate_t, w, h]);
        translate([-1, w/2 - 3, 15]) cube([plate_t + 2, 6, h - 25]);
    }
}

module slm_mount() {
    kinematic_plate();
    translate([27, 5, plate_t]) upright(axis_height + slm_h/2 - plate_t);
    // SLM frame with clear aperture
    translate([27 + plate_t, 30 - slm_w/2 + 25, axis_height - slm_h/2])
        difference() {
            cube([4, slm_w, slm_h]);
            translate([-1, 8, 8]) cube([6, slm_w - 16, slm_h - 16]);
        }
}

module phone_cradle() {
    kinematic_plate();
    translate([10, 30 - phone_w/2, plate_t])
        difference() {
            cube([phone_t + 8, phone_w + 8, 90]);
            translate([4, 4, 6]) cube([phone_t, phone_w, 90]);
            // camera window (position per device; measure before printing)
            translate([-1, phone_w/2 - 12, 55]) cube([phone_t + 10, 32, 32]);
        }
}

module optic_holder(clear_d = 25.4) {  // 1" optic, commercial kinematic mount seat
    kinematic_plate(50, 50);
    translate([22, 5, plate_t]) upright(axis_height);
    translate([25, 25, axis_height]) rotate([0, 90, 0])
        difference() {
            cylinder(h = 6, r = clear_d/2 + 5);
            translate([0, 0, -1]) cylinder(h = 8, r = clear_d/2);
        }
}

module light_shield(length = 120) {
    // matte-black enclosure section; laser safety containment, not cosmetic
    difference() {
        cube([length, 110, axis_height + 55]);
        translate([-1, 3, 3]) cube([length + 2, 104, axis_height + 52]);
    }
}

// --- assembly preview (spacing parametric; verify fit) ---
rail();
translate([10, -20, rail_size]) phone_cradle();
translate([110, -20, rail_size]) optic_holder();          // relay / spatial filter
translate([180, -20, rail_size]) slm_mount();
translate([250, -20, rail_size]) optic_holder(12.7);      // measurement pick-off
// light_shield();  // enable for enclosure print
