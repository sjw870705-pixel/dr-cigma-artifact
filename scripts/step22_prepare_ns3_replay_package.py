#!/usr/bin/env python3
"""Step 22: prepare an ns-3 LoRaWAN trace-replay package.

This script does not tune DR-CIGMA. It repackages the exported Step21
devices/events into a small ns-3/signetlabdei-lorawan replay artifact so the
same fixed configurations can be evaluated in an external simulator.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
from pathlib import Path


NS3_REPLAY_CPP = r'''/*
 * DR-CIGMA trace replay for the signetlabdei ns-3 LoRaWAN module.
 *
 * This scratch program reads fixed devices/gateways/events exported by
 * Step21 and schedules uplinks at the exact event timestamps. It is intended
 * for cross-validation only; it does not implement or tune DR-CIGMA.
 */

#include "ns3/core-module.h"
#include "ns3/lorawan-module.h"
#include "ns3/mobility-helper.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

using namespace ns3;
using namespace lorawan;

NS_LOG_COMPONENT_DEFINE("DrCigmaTraceReplay");

struct DeviceRow
{
    uint32_t deviceId;
    double x;
    double y;
    uint8_t sf;
    double txPowerDbm;
    uint32_t payloadBytes;
};

struct GatewayRow
{
    uint32_t gatewayId;
    double x;
    double y;
};

struct EventRow
{
    uint32_t eventId;
    uint32_t deviceId;
    double startS;
    uint32_t payloadBytes;
    uint8_t sf;
    double txPowerDbm;
};

static std::set<uint64_t> g_scheduledUids;
static std::set<uint64_t> g_phyStartedUids;
static std::set<uint64_t> g_receivedUids;
static std::set<uint64_t> g_interferedUids;
static std::set<uint64_t> g_underSensitivityUids;
static std::map<uint64_t, uint32_t> g_uidToEventId;
static std::map<uint64_t, uint32_t> g_uidToDeviceId;
static std::map<uint32_t, uint64_t> g_eventIdToUid;
static std::map<uint32_t, uint32_t> g_nodeIdToGatewayId;
static std::map<uint64_t, std::set<uint32_t>> g_receivedGateways;
static std::map<uint64_t, std::set<uint32_t>> g_interferedGateways;
static std::map<uint64_t, std::set<uint32_t>> g_underSensitivityGateways;

std::vector<std::string>
SplitCsvLine(const std::string& line)
{
    std::vector<std::string> out;
    std::stringstream ss(line);
    std::string item;
    while (std::getline(ss, item, ','))
    {
        out.push_back(item);
    }
    return out;
}

uint8_t
SfToDataRate(uint8_t sf)
{
    if (sf < 7)
    {
        sf = 7;
    }
    if (sf > 12)
    {
        sf = 12;
    }
    return static_cast<uint8_t>(12 - sf);
}

double
RequiredSnrDb(uint8_t sf)
{
    switch (sf)
    {
    case 7:
        return -7.5;
    case 8:
        return -10.0;
    case 9:
        return -12.5;
    case 10:
        return -15.0;
    case 11:
        return -17.5;
    default:
        return -20.0;
    }
}

double
NoiseDbm()
{
    return -174.0 + 10.0 * std::log10(125000.0) + 6.0;
}

double
LoraAirtimeSeconds(uint8_t sf, uint32_t payloadBytes)
{
    const double bw = 125000.0;
    const double preamble = 8.0;
    const double ih = 0.0;
    const double crc = 1.0;
    const double cr = 1.0;
    const double de = sf >= 11 ? 1.0 : 0.0;
    const double tsym = std::pow(2.0, static_cast<double>(sf)) / bw;
    const double tpreamble = (preamble + 4.25) * tsym;
    const double numerator = 8.0 * payloadBytes - 4.0 * sf + 28.0 + 16.0 * crc - 20.0 * ih;
    const double denominator = 4.0 * (sf - 2.0 * de);
    const double payloadSym = 8.0 + std::max(std::ceil(numerator / denominator) * (cr + 4.0), 0.0);
    return tpreamble + payloadSym * tsym;
}

double
RxPowerDbm(const DeviceRow& device, const GatewayRow& gateway, double pathLossExponent, double referenceLossDb)
{
    const double dx = device.x - gateway.x;
    const double dy = device.y - gateway.y;
    const double distance = std::sqrt(dx * dx + dy * dy + 13.8 * 13.8);
    const double pathLoss = referenceLossDb + 10.0 * pathLossExponent * std::log10(std::max(distance, 1.0));
    return device.txPowerDbm - pathLoss;
}

std::string
DerivedTracePath(const std::string& outCsv, const std::string& suffix)
{
    if (outCsv.size() >= 4 && outCsv.substr(outCsv.size() - 4) == ".csv")
    {
        return outCsv.substr(0, outCsv.size() - 4) + suffix + ".csv";
    }
    return outCsv + suffix + ".csv";
}

std::vector<DeviceRow>
ReadDevices(const std::string& path)
{
    std::ifstream input(path);
    if (!input.is_open())
    {
        NS_FATAL_ERROR("Cannot open devices CSV: " << path);
    }
    std::string line;
    std::getline(input, line);
    std::vector<DeviceRow> rows;
    while (std::getline(input, line))
    {
        if (line.empty())
        {
            continue;
        }
        auto parts = SplitCsvLine(line);
        if (parts.size() < 7)
        {
            NS_FATAL_ERROR("Bad devices CSV row: " << line);
        }
        rows.push_back(DeviceRow{static_cast<uint32_t>(std::stoul(parts[0])),
                                 std::stod(parts[1]),
                                 std::stod(parts[2]),
                                 static_cast<uint8_t>(std::stoul(parts[3])),
                                 std::stod(parts[4]),
                                 static_cast<uint32_t>(std::stoul(parts[5]))});
    }
    std::sort(rows.begin(), rows.end(), [](const DeviceRow& a, const DeviceRow& b) {
        return a.deviceId < b.deviceId;
    });
    return rows;
}

std::vector<GatewayRow>
ReadGateways(const std::string& path)
{
    std::ifstream input(path);
    if (!input.is_open())
    {
        NS_FATAL_ERROR("Cannot open gateways CSV: " << path);
    }
    std::string line;
    std::getline(input, line);
    std::vector<GatewayRow> rows;
    while (std::getline(input, line))
    {
        if (line.empty())
        {
            continue;
        }
        auto parts = SplitCsvLine(line);
        if (parts.size() < 3)
        {
            NS_FATAL_ERROR("Bad gateways CSV row: " << line);
        }
        rows.push_back(GatewayRow{static_cast<uint32_t>(std::stoul(parts[0])),
                                  std::stod(parts[1]),
                                  std::stod(parts[2])});
    }
    std::sort(rows.begin(), rows.end(), [](const GatewayRow& a, const GatewayRow& b) {
        return a.gatewayId < b.gatewayId;
    });
    return rows;
}

std::vector<EventRow>
ReadEvents(const std::string& path)
{
    std::ifstream input(path);
    if (!input.is_open())
    {
        NS_FATAL_ERROR("Cannot open events CSV: " << path);
    }
    std::string line;
    std::getline(input, line);
    std::vector<EventRow> rows;
    while (std::getline(input, line))
    {
        if (line.empty())
        {
            continue;
        }
        auto parts = SplitCsvLine(line);
        if (parts.size() < 6)
        {
            NS_FATAL_ERROR("Bad events CSV row: " << line);
        }
        rows.push_back(EventRow{static_cast<uint32_t>(std::stoul(parts[0])),
                                static_cast<uint32_t>(std::stoul(parts[1])),
                                std::stod(parts[2]),
                                static_cast<uint32_t>(std::stoul(parts[3])),
                                static_cast<uint8_t>(std::stoul(parts[4])),
                                std::stod(parts[5])});
    }
    std::sort(rows.begin(), rows.end(), [](const EventRow& a, const EventRow& b) {
        return a.startS < b.startS;
    });
    return rows;
}

void
OnTransmissionCallback(Ptr<const Packet> packet, uint32_t senderNodeId)
{
    g_phyStartedUids.insert(packet->GetUid());
}

void
OnPacketReceptionCallback(Ptr<const Packet> packet, uint32_t receiverNodeId)
{
    g_receivedUids.insert(packet->GetUid());
    auto it = g_nodeIdToGatewayId.find(receiverNodeId);
    if (it != g_nodeIdToGatewayId.end())
    {
        g_receivedGateways[packet->GetUid()].insert(it->second);
    }
}

void
OnInterferenceCallback(Ptr<const Packet> packet, uint32_t receiverNodeId)
{
    g_interferedUids.insert(packet->GetUid());
    auto it = g_nodeIdToGatewayId.find(receiverNodeId);
    if (it != g_nodeIdToGatewayId.end())
    {
        g_interferedGateways[packet->GetUid()].insert(it->second);
    }
}

void
OnUnderSensitivityCallback(Ptr<const Packet> packet, uint32_t receiverNodeId)
{
    g_underSensitivityUids.insert(packet->GetUid());
    auto it = g_nodeIdToGatewayId.find(receiverNodeId);
    if (it != g_nodeIdToGatewayId.end())
    {
        g_underSensitivityGateways[packet->GetUid()].insert(it->second);
    }
}

void
SendTracePacket(Ptr<Node> node,
                uint32_t eventId,
                uint32_t deviceId,
                uint32_t payloadBytes,
                uint8_t sf,
                double txPowerDbm)
{
    Ptr<LoraNetDevice> loraDevice = DynamicCast<LoraNetDevice>(node->GetDevice(0));
    Ptr<EndDeviceLorawanMac> mac = DynamicCast<EndDeviceLorawanMac>(loraDevice->GetMac());
    mac->SetDataRate(SfToDataRate(sf));
    mac->SetTransmissionPowerDbm(txPowerDbm);

    Ptr<Packet> packet = Create<Packet>(payloadBytes);
    g_scheduledUids.insert(packet->GetUid());
    g_uidToEventId[packet->GetUid()] = eventId;
    g_uidToDeviceId[packet->GetUid()] = deviceId;
    g_eventIdToUid[eventId] = packet->GetUid();
    loraDevice->Send(packet);
}

void
WritePacketTrace(const std::string& path,
                 const std::vector<DeviceRow>& devices,
                 const std::vector<GatewayRow>& gateways,
                 const std::vector<EventRow>& events,
                 double pathLossExponent,
                 double referenceLossDb)
{
    std::map<uint32_t, DeviceRow> deviceById;
    for (const auto& device : devices)
    {
        deviceById[device.deviceId] = device;
    }

    std::ofstream out(path, std::ofstream::out | std::ofstream::trunc);
    out << "event_id,uid,device_id,sf,tx_power_dbm,start_s,end_s,best_gateway,best_rssi_dbm,"
           "best_snr_db,decoded,fail_under_sensitivity,fail_interference,decoded_gateway_count,"
           "receivable_gateway_count,interference_gateway_count,under_sensitivity_gateway_count\n";

    for (const auto& event : events)
    {
        const auto& device = deviceById[event.deviceId];
        uint64_t uid = 0;
        auto uidIt = g_eventIdToUid.find(event.eventId);
        if (uidIt != g_eventIdToUid.end())
        {
            uid = uidIt->second;
        }

        uint32_t bestGateway = 0;
        double bestRssi = -1e9;
        uint32_t receivable = 0;
        for (const auto& gateway : gateways)
        {
            const double rssi = RxPowerDbm(device, gateway, pathLossExponent, referenceLossDb);
            const double snr = rssi - NoiseDbm();
            if (rssi > bestRssi)
            {
                bestRssi = rssi;
                bestGateway = gateway.gatewayId;
            }
            if (snr >= RequiredSnrDb(event.sf))
            {
                receivable++;
            }
        }
        const double bestSnr = bestRssi - NoiseDbm();
        const bool decoded = g_receivedUids.count(uid) > 0;
        const bool failUnder = g_underSensitivityUids.count(uid) > 0;
        const bool failInterference = g_interferedUids.count(uid) > 0;
        const uint32_t decodedGateways = g_receivedGateways.count(uid) ? g_receivedGateways[uid].size() : 0;
        const uint32_t interferenceGateways =
            g_interferedGateways.count(uid) ? g_interferedGateways[uid].size() : 0;
        const uint32_t underGateways =
            g_underSensitivityGateways.count(uid) ? g_underSensitivityGateways[uid].size() : 0;

        out << event.eventId << "," << uid << "," << event.deviceId << ","
            << static_cast<uint32_t>(event.sf) << "," << event.txPowerDbm << "," << event.startS
            << "," << event.startS + LoraAirtimeSeconds(event.sf, event.payloadBytes) << ","
            << bestGateway << "," << bestRssi << "," << bestSnr << "," << (decoded ? 1 : 0)
            << "," << (failUnder ? 1 : 0) << "," << (failInterference ? 1 : 0) << ","
            << decodedGateways << "," << receivable << "," << interferenceGateways << ","
            << underGateways << "\n";
    }
    out.close();
}

void
WriteConflictTrace(const std::string& path,
                   const std::vector<DeviceRow>& devices,
                   const std::vector<GatewayRow>& gateways,
                   const std::vector<EventRow>& events,
                   double pathLossExponent,
                   double referenceLossDb)
{
    std::map<uint32_t, DeviceRow> deviceById;
    for (const auto& device : devices)
    {
        deviceById[device.deviceId] = device;
    }

    std::ofstream out(path, std::ofstream::out | std::ofstream::trunc);
    out << "victim_event_id,victim_uid,victim_device_id,interferer_event_id,interferer_uid,"
           "interferer_device_id,gateway_id,time_overlap_s,same_sf,rssi_gap_db,"
           "capture_margin_db,victim_failed_interference_at_gateway,"
           "victim_failed_under_sensitivity_at_gateway,victim_decoded,contributes_to_failure\n";

    std::vector<EventRow> active;
    for (const auto& event : events)
    {
        const double start = event.startS;
        active.erase(std::remove_if(active.begin(),
                                    active.end(),
                                    [start](const EventRow& old) {
                                        return old.startS + LoraAirtimeSeconds(old.sf, old.payloadBytes) <= start;
                                    }),
                     active.end());

        for (const auto& old : active)
        {
            const double endA = event.startS + LoraAirtimeSeconds(event.sf, event.payloadBytes);
            const double endB = old.startS + LoraAirtimeSeconds(old.sf, old.payloadBytes);
            const double overlap = std::min(endA, endB) - std::max(event.startS, old.startS);
            if (overlap <= 0.0 || event.deviceId == old.deviceId)
            {
                continue;
            }

            const uint64_t uidA = g_eventIdToUid.count(event.eventId) ? g_eventIdToUid[event.eventId] : 0;
            const uint64_t uidB = g_eventIdToUid.count(old.eventId) ? g_eventIdToUid[old.eventId] : 0;
            const bool sameSf = event.sf == old.sf;
            const double threshold = sameSf ? 6.0 : 0.0;

            for (const auto& gateway : gateways)
            {
                const double rssiA =
                    RxPowerDbm(deviceById[event.deviceId], gateway, pathLossExponent, referenceLossDb);
                const double rssiB =
                    RxPowerDbm(deviceById[old.deviceId], gateway, pathLossExponent, referenceLossDb);

                auto writeDirectional = [&](const EventRow& victim,
                                            uint64_t victimUid,
                                            const EventRow& interferer,
                                            uint64_t interfererUid,
                                            double victimRssi,
                                            double interfererRssi) {
                    const double rssiGap = victimRssi - interfererRssi;
                    const double captureMargin = rssiGap - threshold;
                    const bool failedInterferenceAtGateway =
                        g_interferedGateways.count(victimUid) &&
                        g_interferedGateways[victimUid].count(gateway.gatewayId) > 0;
                    const bool failedUnderAtGateway =
                        g_underSensitivityGateways.count(victimUid) &&
                        g_underSensitivityGateways[victimUid].count(gateway.gatewayId) > 0;
                    const bool decoded = g_receivedUids.count(victimUid) > 0;
                    const bool contributes = failedInterferenceAtGateway && captureMargin <= 0.0;
                    out << victim.eventId << "," << victimUid << "," << victim.deviceId << ","
                        << interferer.eventId << "," << interfererUid << "," << interferer.deviceId << ","
                        << gateway.gatewayId << "," << overlap << "," << (sameSf ? 1 : 0) << ","
                        << rssiGap << "," << captureMargin << "," << (failedInterferenceAtGateway ? 1 : 0)
                        << "," << (failedUnderAtGateway ? 1 : 0) << "," << (decoded ? 1 : 0)
                        << "," << (contributes ? 1 : 0) << "\n";
                };

                writeDirectional(event, uidA, old, uidB, rssiA, rssiB);
                writeDirectional(old, uidB, event, uidA, rssiB, rssiA);
            }
        }
        active.push_back(event);
    }
    out.close();
}

int
main(int argc, char* argv[])
{
    std::string devicesCsv = "ns3_devices.csv";
    std::string gatewaysCsv = "ns3_gateways.csv";
    std::string eventsCsv = "ns3_events.csv";
    std::string outCsv = "ns3_replay_metrics.csv";
    std::string interferenceMatrix = "goursaud";
    double simulationTimeSeconds = 360.0;
    double pathLossExponent = 3.76;
    double referenceLossDb = 7.7;
    uint32_t maxReceptionPaths = 8;

    CommandLine cmd(__FILE__);
    cmd.AddValue("devicesCsv", "Simplified devices CSV", devicesCsv);
    cmd.AddValue("gatewaysCsv", "Simplified gateways CSV", gatewaysCsv);
    cmd.AddValue("eventsCsv", "Simplified events CSV", eventsCsv);
    cmd.AddValue("outCsv", "Output metrics CSV", outCsv);
    cmd.AddValue("interferenceMatrix", "Interference matrix: goursaud or aloha", interferenceMatrix);
    cmd.AddValue("simulationTime", "Simulation time in seconds", simulationTimeSeconds);
    cmd.AddValue("pathLossExponent", "Log-distance path loss exponent", pathLossExponent);
    cmd.AddValue("referenceLossDb", "Reference loss at 1 m", referenceLossDb);
    cmd.AddValue("maxReceptionPaths", "Gateway reception paths", maxReceptionPaths);
    cmd.Parse(argc, argv);

    if (interferenceMatrix == "aloha")
    {
        LoraInterferenceHelper::collisionMatrix = LoraInterferenceHelper::ALOHA;
    }
    else
    {
        LoraInterferenceHelper::collisionMatrix = LoraInterferenceHelper::GOURSAUD;
    }

    auto devices = ReadDevices(devicesCsv);
    auto gatewaysData = ReadGateways(gatewaysCsv);
    auto events = ReadEvents(eventsCsv);

    Ptr<LogDistancePropagationLossModel> loss = CreateObject<LogDistancePropagationLossModel>();
    loss->SetPathLossExponent(pathLossExponent);
    loss->SetReference(1, referenceLossDb);
    Ptr<PropagationDelayModel> delay = CreateObject<ConstantSpeedPropagationDelayModel>();
    Ptr<LoraChannel> channel = CreateObject<LoraChannel>(loss, delay);

    LoraPhyHelper phyHelper = LoraPhyHelper();
    phyHelper.SetChannel(channel);
    phyHelper.SetMaxReceptionPaths(maxReceptionPaths);

    LorawanMacHelper macHelper = LorawanMacHelper();
    macHelper.SetRegion(LorawanMacHelper::ALOHA);

    LoraHelper helper = LoraHelper();
    helper.EnablePacketTracking();

    NodeContainer endDevices;
    endDevices.Create(devices.size());
    Ptr<ListPositionAllocator> deviceAllocator = CreateObject<ListPositionAllocator>();
    for (const auto& device : devices)
    {
        deviceAllocator->Add(Vector(device.x, device.y, 1.2));
    }
    MobilityHelper deviceMobility;
    deviceMobility.SetPositionAllocator(deviceAllocator);
    deviceMobility.SetMobilityModel("ns3::ConstantPositionMobilityModel");
    deviceMobility.Install(endDevices);

    Ptr<LoraDeviceAddressGenerator> addrGen = CreateObject<LoraDeviceAddressGenerator>(54, 1864);
    macHelper.SetAddressGenerator(addrGen);
    phyHelper.SetDeviceType(LoraPhyHelper::ED);
    macHelper.SetDeviceType(LorawanMacHelper::ED_A);
    helper.Install(phyHelper, macHelper, endDevices);

    for (const auto& device : devices)
    {
        Ptr<LoraNetDevice> loraDevice =
            DynamicCast<LoraNetDevice>(endDevices.Get(device.deviceId)->GetDevice(0));
        Ptr<EndDeviceLorawanMac> mac = DynamicCast<EndDeviceLorawanMac>(loraDevice->GetMac());
        mac->SetUplinkAdrBit(false);
        mac->SetDataRate(SfToDataRate(device.sf));
        mac->SetTransmissionPowerDbm(device.txPowerDbm);

        Ptr<EndDeviceLoraPhy> phy = DynamicCast<EndDeviceLoraPhy>(loraDevice->GetPhy());
        phy->SetSpreadingFactor(device.sf);
        phy->SetFrequency(868100000);
        phy->TraceConnectWithoutContext("StartSending", MakeCallback(&OnTransmissionCallback));
    }

    NodeContainer gateways;
    gateways.Create(gatewaysData.size());
    Ptr<ListPositionAllocator> gatewayAllocator = CreateObject<ListPositionAllocator>();
    for (const auto& gateway : gatewaysData)
    {
        gatewayAllocator->Add(Vector(gateway.x, gateway.y, 15.0));
    }
    MobilityHelper gatewayMobility;
    gatewayMobility.SetPositionAllocator(gatewayAllocator);
    gatewayMobility.SetMobilityModel("ns3::ConstantPositionMobilityModel");
    gatewayMobility.Install(gateways);

    phyHelper.SetDeviceType(LoraPhyHelper::GW);
    macHelper.SetDeviceType(LorawanMacHelper::GW);
    helper.Install(phyHelper, macHelper, gateways);

    uint32_t gatewayIndex = 0;
    for (auto node = gateways.Begin(); node != gateways.End(); ++node, ++gatewayIndex)
    {
        g_nodeIdToGatewayId[(*node)->GetId()] = gatewaysData[gatewayIndex].gatewayId;
        Ptr<LoraNetDevice> loraDevice = DynamicCast<LoraNetDevice>((*node)->GetDevice(0));
        Ptr<LoraPhy> phy = loraDevice->GetPhy();
        phy->TraceConnectWithoutContext("ReceivedPacket", MakeCallback(&OnPacketReceptionCallback));
        phy->TraceConnectWithoutContext("LostPacketBecauseInterference",
                                        MakeCallback(&OnInterferenceCallback));
        phy->TraceConnectWithoutContext("LostPacketBecauseUnderSensitivity",
                                        MakeCallback(&OnUnderSensitivityCallback));
    }

    for (const auto& event : events)
    {
        Simulator::Schedule(Seconds(event.startS),
                            &SendTracePacket,
                            endDevices.Get(event.deviceId),
                            event.eventId,
                            event.deviceId,
                            event.payloadBytes,
                            event.sf,
                            event.txPowerDbm);
    }

    Simulator::Stop(Seconds(simulationTimeSeconds + 30.0));
    Simulator::Run();
    Simulator::Destroy();

    const double generated = static_cast<double>(events.size());
    const double delivered = static_cast<double>(g_receivedUids.size());
    const double pdr = generated > 0.0 ? delivered / generated : 0.0;
    const double phyStarted = static_cast<double>(g_phyStartedUids.size());
    const double interferenceFailures = static_cast<double>(g_interferedUids.size());
    const double sensitivityFailures = static_cast<double>(g_underSensitivityUids.size());

    std::ofstream out(outCsv, std::ofstream::out | std::ofstream::trunc);
    out << "generated,phy_started,delivered,pdr,interference_failures,under_sensitivity_failures,"
           "interference_rate,under_sensitivity_rate,interference_matrix,path_loss_exponent,"
           "reference_loss_db,max_reception_paths\n";
    out << generated << "," << phyStarted << "," << delivered << "," << pdr << ","
        << interferenceFailures << "," << sensitivityFailures << ","
        << (generated > 0.0 ? interferenceFailures / generated : 0.0) << ","
        << (generated > 0.0 ? sensitivityFailures / generated : 0.0) << ","
        << interferenceMatrix << "," << pathLossExponent << "," << referenceLossDb << ","
        << maxReceptionPaths << "\n";
    out.close();

    WritePacketTrace(DerivedTracePath(outCsv, "_packets"),
                     devices,
                     gatewaysData,
                     events,
                     pathLossExponent,
                     referenceLossDb);
    WriteConflictTrace(DerivedTracePath(outCsv, "_conflicts"),
                       devices,
                       gatewaysData,
                       events,
                       pathLossExponent,
                       referenceLossDb);

    std::cout << "DR-CIGMA ns-3 trace replay: generated=" << generated
              << " phy_started=" << phyStarted << " delivered=" << delivered << " pdr=" << pdr
              << " interference=" << interferenceFailures
              << " under_sensitivity=" << sensitivityFailures << std::endl;

    return 0;
}
'''


RUN_SH = r'''#!/usr/bin/env bash
set -euo pipefail

NS3_DIR="${NS3_DIR:-$HOME/ns-3-dev}"
ORIGINAL_PACKAGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_DIR="${NS3_REPLAY_LINK:-/tmp/dr_cigma_ns3_replay_package}"
NS3_PATH_LOSS_EXPONENT="${NS3_PATH_LOSS_EXPONENT:-2.08}"
NS3_REFERENCE_LOSS_DB="${NS3_REFERENCE_LOSS_DB:-65.01}"

ln -sfn "$ORIGINAL_PACKAGE_DIR" "$PACKAGE_DIR"

cp "$PACKAGE_DIR/scratch/dr-cigma-trace-replay.cc" "$NS3_DIR/scratch/dr-cigma-trace-replay.cc"

while IFS=, read -r scenario seed method devices gateways events out_goursaud out_aloha; do
  if [[ "$scenario" == "scenario_id" ]]; then
    continue
  fi
  echo "[ns-3] $scenario seed=$seed method=$method matrix=goursaud"
  cmd_g="scratch/dr-cigma-trace-replay --devicesCsv=$PACKAGE_DIR/$devices --gatewaysCsv=$PACKAGE_DIR/$gateways --eventsCsv=$PACKAGE_DIR/$events --outCsv=$PACKAGE_DIR/$out_goursaud --interferenceMatrix=goursaud --pathLossExponent=$NS3_PATH_LOSS_EXPONENT --referenceLossDb=$NS3_REFERENCE_LOSS_DB"
  (cd "$NS3_DIR" && ./ns3 run "$cmd_g")
  echo "[ns-3] $scenario seed=$seed method=$method matrix=aloha"
  cmd_a="scratch/dr-cigma-trace-replay --devicesCsv=$PACKAGE_DIR/$devices --gatewaysCsv=$PACKAGE_DIR/$gateways --eventsCsv=$PACKAGE_DIR/$events --outCsv=$PACKAGE_DIR/$out_aloha --interferenceMatrix=aloha --pathLossExponent=$NS3_PATH_LOSS_EXPONENT --referenceLossDb=$NS3_REFERENCE_LOSS_DB"
  (cd "$NS3_DIR" && ./ns3 run "$cmd_a")
done < "$PACKAGE_DIR/ns3_replay_manifest.csv"
'''


INSTALL_SH = r'''#!/usr/bin/env bash
set -euo pipefail

sudo apt update
sudo apt install -y g++ python3 cmake ninja-build git ccache

if [[ ! -d "$HOME/ns-3-dev" ]]; then
  git clone https://gitlab.com/nsnam/ns-3-dev.git "$HOME/ns-3-dev"
fi

cd "$HOME/ns-3-dev"
if [[ ! -d src/lorawan ]]; then
  git clone https://github.com/signetlabdei/lorawan src/lorawan
fi

tag="$(< src/lorawan/NS3-VERSION)"
tag="${tag#release }"
git checkout "$tag" || true

./ns3 configure --enable-examples --enable-modules lorawan
./ns3 build
'''


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare ns-3 LoRaWAN replay package for Step21 exports.")
    parser.add_argument("--manifest", type=Path, default=Path("results/mvp/step21_cross_validation/manifest.csv"))
    parser.add_argument("--out-dir", type=Path, default=Path("results/mvp/step22_ns3_replay_package"))
    parser.add_argument("--paper-dir", type=Path, default=Path("paper_draft"))
    parser.add_argument("--scenarios", type=str, default="n360,n480")
    parser.add_argument(
        "--methods",
        type=str,
        default="ADR-Random,FADR-reimpl,EXPLoRa-C-reimpl,NominalOnly-Full,DR-CIGMA-Full",
    )
    return parser.parse_args()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def method_slug(method: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", method).strip("_")


def scenario_prefix(scenario_id: str) -> str:
    return scenario_id.split("_", 1)[0]


def selected(row: dict[str, str], scenario_tokens: set[str], methods: set[str]) -> bool:
    return scenario_prefix(row["scenario_id"]) in scenario_tokens and ("*" in methods or row["method"] in methods)


def simplify_gateways(src: Path, dst: Path) -> None:
    rows = []
    for row in read_csv(src):
        rows.append({"gateway_id": row["gateway_id"], "x_m": row["x_m"], "y_m": row["y_m"]})
    write_csv(dst, rows)


def simplify_devices(src: Path, dst: Path) -> None:
    rows = []
    for row in read_csv(src):
        rows.append(
            {
                "device_id": row["device_id"],
                "x_m": row["x_m"],
                "y_m": row["y_m"],
                "sf": row["sf"],
                "tx_power_dbm": row["tx_power_dbm"],
                "payload_bytes": row["payload_bytes"],
                "period_s": row["period_s"],
                "start_offset_s": row["start_offset_s"],
            }
        )
    write_csv(dst, rows)


def simplify_events(src: Path, dst: Path) -> None:
    rows = []
    for row in read_csv(src):
        rows.append(
            {
                "event_id": row["event_id"],
                "device_id": row["device_id"],
                "start_s": row["start_s"],
                "payload_bytes": row["payload_bytes"],
                "sf": row["sf"],
                "tx_power_dbm": row["tx_power_dbm"],
            }
        )
    write_csv(dst, rows)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_readme(path: Path, package_rows: list[dict[str, object]]) -> None:
    lines = [
        "# Step22 ns-3 LoRaWAN Replay Package\n\n",
        "This package replays fixed DR-CIGMA Step21 traces in the signetlabdei ns-3 LoRaWAN module.\n\n",
        "It does not change DR-CIGMA. The same exported `devices.csv/events.csv` configurations are converted to simplified ns-3 CSV files.\n\n",
        "## Required ns-3 Module\n\n",
        "- Module: `signetlabdei/lorawan`\n",
        "- Required ns-3 version from module `NS3-VERSION`: `ns-3.47`\n",
        "- Ubuntu packages: `g++ python3 cmake ninja-build git ccache`\n\n",
        "## Files\n\n",
        "- `scratch/dr-cigma-trace-replay.cc`: ns-3 scratch program.\n",
        "- `scenarios/`: n360/n480 fixed replay inputs.\n",
        "- `ns3_replay_manifest.csv`: commands consume this manifest.\n",
        "- `install_ns3_lorawan_ubuntu.sh`: convenience setup script for Ubuntu/WSL.\n",
        "- `run_ns3_replay.sh`: runs each scenario with `goursaud` and `aloha` matrices.\n\n",
        "## How To Run In Ubuntu/WSL\n\n",
        "```bash\n",
        "cd /path/to/step22_ns3_replay_package\n",
        "bash install_ns3_lorawan_ubuntu.sh\n",
        "NS3_DIR=$HOME/ns-3-dev bash run_ns3_replay.sh\n",
        "```\n\n",
        "## Packaged Cases\n\n",
        "| Scenario | Seed | Method |\n",
        "|---|---:|---|\n",
    ]
    for row in package_rows:
        lines.append(f"| {row['scenario_id']} | {row['seed']} | {row['method']} |\n")
    path.write_text("".join(lines), encoding="utf-8")


def write_report(path: Path, out_dir: Path, package_rows: list[dict[str, object]]) -> None:
    lines = [
        "# Step 22: ns-3 LoRaWAN Replay Package\n\n",
        "## Purpose\n\n",
        "This step prepares the ns-3 cross-validation path without changing DR-CIGMA. "
        "It reuses the Step21 fixed `devices.csv/events.csv` exports and converts only the file format needed by ns-3.\n\n",
        "## Why ns-3 First\n\n",
        "- FLoRa requires OMNeT++/INET and is heavier to install on this Windows machine.\n",
        "- The signetlabdei LoRaWAN module is command-line friendly and exposes `LoraInterferenceHelper` matrices.\n",
        "- The module supports both `GOURSAUD` cross-SF interference and `ALOHA` same-SF-like comparison, which is exactly the external-model check we need after LoRaSim-kernel replay.\n\n",
        "## Local Environment Status\n\n",
        "- Windows has Git and Python.\n",
        "- Windows does not currently have `cmake` or `g++`.\n",
        "- WSL exists but no Linux distribution is installed.\n",
        "- Therefore the package is prepared locally, but ns-3 cannot be compiled in this environment yet.\n\n",
        "## Package\n\n",
        f"- Package root: `{out_dir.as_posix()}`\n",
        f"- ns-3 scratch program: `{(out_dir / 'scratch/dr-cigma-trace-replay.cc').as_posix()}`\n",
        f"- Replay manifest: `{(out_dir / 'ns3_replay_manifest.csv').as_posix()}`\n\n",
        "## Packaged Experiments\n\n",
        "| Scenario | Seed | Method | Internal nominal expected PDR |\n",
        "|---|---:|---|---:|\n",
    ]
    for row in package_rows:
        lines.append(
            f"| {row['scenario_id']} | {row['seed']} | {row['method']} | "
            f"{float(row['internal_nominal_expected_pdr']):.4f} |\n"
        )
    lines.extend(
        [
            "\n## Replay Design\n\n",
            "- Devices and gateways are placed from exported coordinates.\n",
            "- SF and transmission power are fixed from `devices.csv/events.csv`.\n",
            "- Uplinks are scheduled from `events.csv`, preserving the Step21 packet timeline.\n",
            "- `LorawanMacHelper::ALOHA` region is used to avoid duty-cycle postponement changing the trace.\n",
            "- `--interferenceMatrix=goursaud` is the primary ns-3 cross-SF check.\n",
            "- `--interferenceMatrix=aloha` is a conservative LoRaSim-like same-SF boundary check.\n\n",
            "## Expected Interpretation\n\n",
            "The ns-3 result should not be expected to numerically match Step15/Step21, because ns-3 computes its own path loss, sensitivity, and interference outcomes. "
            "The required evidence is trend-level: DR-CIGMA should remain better than ADR in dense n360/n480 settings, and its advantage should be stronger under `goursaud` than under the old LoRaSim-style same-SF boundary.\n\n",
            "## Next Action\n\n",
            "Install Ubuntu/WSL or a Linux ns-3 environment, then run `install_ns3_lorawan_ubuntu.sh` followed by `run_ns3_replay.sh`. "
            "After ns-3 output CSVs exist, summarize them into the paper table.\n",
        ]
    )
    path.write_text("".join(lines), encoding="utf-8")


def main() -> None:
    args = parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.paper_dir.mkdir(parents=True, exist_ok=True)
    scenario_tokens = {item.strip() for item in args.scenarios.split(",") if item.strip()}
    methods = {item.strip() for item in args.methods.split(",") if item.strip()}
    manifest_rows = [row for row in read_csv(args.manifest) if selected(row, scenario_tokens, methods)]
    if not manifest_rows:
        raise SystemExit("No manifest rows matched the requested scenarios/methods.")

    package_rows: list[dict[str, object]] = []
    for row in manifest_rows:
        scenario_id = row["scenario_id"]
        seed = int(row["seed"])
        method = row["method"]
        case_dir = args.out_dir / "scenarios" / scenario_id / f"seed_{seed:02d}" / method_slug(method)
        case_dir.mkdir(parents=True, exist_ok=True)
        simplify_gateways(Path(row["gateways_csv"]), case_dir / "ns3_gateways.csv")
        simplify_devices(Path(row["devices_csv"]), case_dir / "ns3_devices.csv")
        simplify_events(Path(row["events_csv"]), case_dir / "ns3_events.csv")
        shutil.copy2(Path(row["scenario_json"]), case_dir / "scenario.json")
        out_goursaud = case_dir / "ns3_metrics_goursaud.csv"
        out_aloha = case_dir / "ns3_metrics_aloha.csv"
        package_rows.append(
            {
                "scenario_id": scenario_id,
                "seed": seed,
                "method": method,
                "devices_csv": (case_dir / "ns3_devices.csv").relative_to(args.out_dir).as_posix(),
                "gateways_csv": (case_dir / "ns3_gateways.csv").relative_to(args.out_dir).as_posix(),
                "events_csv": (case_dir / "ns3_events.csv").relative_to(args.out_dir).as_posix(),
                "out_goursaud_csv": out_goursaud.relative_to(args.out_dir).as_posix(),
                "out_aloha_csv": out_aloha.relative_to(args.out_dir).as_posix(),
                "internal_nominal_expected_pdr": row["nominal_expected_pdr"],
                "internal_shifted_expected_pdr": row["shifted_expected_pdr"],
            }
        )

    write_text(args.out_dir / "scratch/dr-cigma-trace-replay.cc", NS3_REPLAY_CPP)
    write_text(args.out_dir / "run_ns3_replay.sh", RUN_SH)
    write_text(args.out_dir / "install_ns3_lorawan_ubuntu.sh", INSTALL_SH)
    write_csv(
        args.out_dir / "ns3_replay_manifest.csv",
        [
            {
                "scenario_id": row["scenario_id"],
                "seed": row["seed"],
                "method": row["method"],
                "devices_csv": row["devices_csv"],
                "gateways_csv": row["gateways_csv"],
                "events_csv": row["events_csv"],
                "out_goursaud_csv": row["out_goursaud_csv"],
                "out_aloha_csv": row["out_aloha_csv"],
            }
            for row in package_rows
        ],
    )
    write_csv(args.out_dir / "ns3_package_reference_metrics.csv", package_rows)
    write_readme(args.out_dir / "README.md", package_rows)
    write_report(args.paper_dir / "dr_cigma_step22_ns3_replay_package.md", args.out_dir, package_rows)
    print(f"Wrote {args.out_dir / 'README.md'}")
    print(f"Wrote {args.out_dir / 'scratch/dr-cigma-trace-replay.cc'}")
    print(f"Wrote {args.out_dir / 'ns3_replay_manifest.csv'}")
    print(f"Wrote {args.paper_dir / 'dr_cigma_step22_ns3_replay_package.md'}")


if __name__ == "__main__":
    main()
