"""OCT Alveo U280 profile with dynamic VLAN assignment.

Two hosts with two U280 FPGAs.

VLAN A       - Host A NIC to FPGA A eth0
Transit VLAN - FPGA A eth1 to FPGA B eth1
VLAN B       - FPGA B eth0 to Host B NIC

CloudLab dynamically allocates all three VLAN IDs.
"""

import geni.portal as portal
import geni.rspec.pg as pg
import geni.rspec.emulab

# Create portal context and request
pc = portal.Context()
request = pc.makeRequestRSpec()

# UMass cluster
umass = "urn:publicid:IDN+cloudlab.umass.edu+authority+cm"

# Nodes with an additional 100G interface
nodes_100g = ["pc160", "pc161", "pc162", "pc163"]

# Supported operating systems
images = [
    (
        "urn:publicid:IDN+emulab.net+image+emulab-ops//UBUNTU22-64-STD",
        "Ubuntu 22.04"
    ),
    (
        "urn:publicid:IDN+emulab.net+image+emulab-ops//UBUNTU20-64-STD",
        "Ubuntu 20.04"
    ),
]

workflows = ["Vitis", "Vivado"]
versions = ["2023.2", "2023.1"]

# Node selection
pc.defineParameter(
    "nodes",
    "List of nodes",
    portal.ParameterType.STRING,
    "pc162,pc163",
    longDescription=(
        "Enter two distinct available UMass U280 hosts separated "
        "by a comma. The first node is A and the second node is B."
    )
)

# FPGA workflow
pc.defineParameter(
    "workflow",
    "Workflow",
    portal.ParameterType.STRING,
    workflows[0],
    workflows,
    longDescription=(
        "Select Vitis for application acceleration or Vivado "
        "for the traditional workflow."
    )
)

# Tool version
pc.defineParameter(
    "toolVersion",
    "Tool Version",
    portal.ParameterType.STRING,
    versions[0],
    versions
)

# Operating system
pc.defineParameter(
    "osImage",
    "Select Image",
    portal.ParameterType.IMAGE,
    images[0],
    images
)

# Remote desktop
pc.defineParameter(
    "remoteDesktop",
    "Remote Desktop Access",
    portal.ParameterType.BOOLEAN,
    False,
    advanced=False,
    longDescription="Install GNOME desktop and VNC server."
)

# Optional temporary filesystem
pc.defineParameter(
    "tempFileSystemSize",
    "Temporary Filesystem Size",
    portal.ParameterType.INTEGER,
    0,
    advanced=True,
    longDescription="Temporary filesystem size in GB on each host."
)

pc.defineParameter(
    "tempFileSystemMax",
    "Temp Filesystem Max Space",
    portal.ParameterType.BOOLEAN,
    False,
    advanced=True,
    longDescription="Allocate all available temporary disk space."
)

pc.defineParameter(
    "tempFileSystemMount",
    "Temporary Filesystem Mount Point",
    portal.ParameterType.STRING,
    "/mydata",
    advanced=True
)

# Retrieve experiment parameters
params = pc.bindParameters()

nodes = [name.strip() for name in params.nodes.split(",")]

# Validate node selection
if (
    len(nodes) != 2
    or nodes[0] == nodes[1]
    or any(
        not name.startswith("pc") or not name[2:].isdigit()
        for name in nodes
    )
):
    pc.reportError(
        portal.ParameterError(
            "Enter two different UMass host names, for example pc162,pc163.",
            ["nodes"]
        )
    )

if params.tempFileSystemSize < 0:
    pc.reportError(
        portal.ParameterError(
            "Temporary filesystem size must be zero or greater.",
            ["tempFileSystemSize"]
        )
    )

pc.verifyParameters()

# ---------------------------------------------------------
# VLAN configuration
# ---------------------------------------------------------

# Host A NIC <-> FPGA A eth0
host_a = request.LAN("link_vlan_host_a")

# FPGA A eth1 <-> FPGA B eth1
transit = request.LAN("link_vlan_transit")

# FPGA B eth0 <-> Host B NIC
host_b = request.LAN("link_vlan_host_b")

# CloudLab dynamically assigns the VLAN IDs.
# No setVlanTag() calls are required.

for lan in (host_a, transit, host_b):
    lan.vlan_tagging = True
    lan.link_multiplexing = True
    lan.best_effort = True


# ---------------------------------------------------------
# Helper to create and attach an interface
# ---------------------------------------------------------

def attach(node, port, lan, octet):
    iface = node.addInterface()
    iface.component_id = port

    iface.addAddress(
        pg.IPv4Address(
            "192.168.40." + str(octet),
            "255.255.255.0"
        )
    )

    lan.addInterface(iface)


# ---------------------------------------------------------
# Create hosts and FPGAs
# ---------------------------------------------------------

for i, name in enumerate(nodes):

    # Create physical host
    host = request.RawPC(name)
    host.component_manager_id = umass
    host.component_id = name
    host.disk_image = params.osImage

    # Optional blockstore
    if params.tempFileSystemSize > 0 or params.tempFileSystemMax:

        bs = host.Blockstore(
            name + "-bs",
            params.tempFileSystemMount
        )

        if params.tempFileSystemMax:
            bs.size = "0GB"
        else:
            bs.size = "{}GB".format(params.tempFileSystemSize)

        bs.placement = "any"

    # Existing OCT post-boot script
    cmd = (
        "sudo /local/repository/post-boot.sh {} {} {} "
        ">> /local/logs/output_log.txt 2>&1"
    ).format(
        params.workflow,
        params.toolVersion,
        params.remoteDesktop
    )

    host.addService(
        pg.Execute(shell="bash", command=cmd)
    )

    # Create FPGA associated with this host
    fpga = request.RawPC("fpga-" + name)
    fpga.component_manager_id = umass
    fpga.component_id = "fpga-" + name

    fpga.setUseTypeDefaultImage()
    fpga.SubNodeOf(host)

    # Select the local storage VLAN
    if i == 0:
        local_lan = host_a
    else:
        local_lan = host_b

    # -----------------------------------------------------
    # Host commodity NIC
    # -----------------------------------------------------

    if name in nodes_100g:

        # 100G commodity NIC
        attach(
            host,
            "eth3",
            local_lan,
            50 + i
        )

    else:

        # 40G commodity NIC
        attach(
            host,
            "eth2",
            local_lan,
            30 + i
        )

    # -----------------------------------------------------
    # FPGA interfaces
    # -----------------------------------------------------

    # FPGA eth0 connects to its local storage host
    attach(
        fpga,
        "eth0",
        local_lan,
        10 + i
    )

    # FPGA eth1 connects to the other FPGA
    attach(
        fpga,
        "eth1",
        transit,
        20 + i
    )

# Print Request RSpec
pc.printRequestRSpec(request)
