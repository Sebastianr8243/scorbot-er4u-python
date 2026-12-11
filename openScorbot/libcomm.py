# Authors: Jose Luis Pérez Pérez and Yolanda M. Gimeno Rodríguez
# Date:
# Title: Script with the command execution thread.
# University of La Laguna

import libsync
import libhex
import libdef
import time
import conf
import setHome
import moveXYZ
import log
import logging
import motion_profile

#################################################################################
# Script responsible for building motion messages. It is split by joints because
# each joint has a different message structure.
#################################################################################

# Identifier for the program shutdown request
EXIT 	  = conf.readData("general","EXIT")
# Positions of each motor's data bytes within the buffer
#   [base, shoulder, elbow, wrist motor 1, wrist motor 2, gripper]
VEC_POS   = conf.readData("general","VEC_POS")
# Positions of each motor's error bytes within the buffer
#   [base, shoulder, elbow, wrist motor 1, wrist motor 2, gripper]
VEC_ERROR = conf.readData("general", "VEC_ERROR")
# Maximum valid sequence byte value
MAX_COUNT = conf.readData("general","MAX_COUNT")
# Identifier for no errors during the action
DONE 	  = conf.readData("general","DONE")
# Delay before making a read request after a write
WRITE	  = conf.readData("general","WRITE")
# Delay before starting the next message after a read request
READ	  = conf.readData("general","READ")
HANDOFF_POLL_S = 0.001	# ours (PL138): how often execute looks for the byte syncro hands over
# The jogs fault on libdef.impacto (the vendor's ImpactDetect, LEDGER.md PL98), not on the
# configured MAX_ERROR, which only legacy homing (setHome.py) still uses.
# Result code for a jog ended early by a stop request (libdef.error_msg)
STOPPED   = 14
# Order for following a stream of base/shoulder/elbow setpoints (SDK only)
STREAM    = 21
# Order for the vendor-style home (SDK only): scorbot/vendor_home.py decides every message
VENDOR_HOME = 22
# Order for the post-Home gripper move (SDK only): scorbot/vendor_gripper.py decides every message, same runner
VENDOR_GRIPPER = 23
VENDOR_IO = 24
# Order for the torque (PWM) readout (SDK only): scorbot/vendor_torque.py, same runner; 24 is the outputs (PR #86)
VENDOR_TORQUE = 25
# Order for the joint velocity jog (SDK only): scorbot/vendor_manual.py, same runner
VENDOR_MANUAL = 26

#------------------------------ARGUMENTOS USADOS-------------------------------#
# b_1		-> Byte de secuencia
# epout		-> Objeto de endpoint de salida de la controladora
# epin		-> Objeto de enpoint de entrada de la controladora
# buffer	-> Vector que almacena los datos de la ultima lectura
# orden		-> Introduce la orden a seguir. Diferencia el sentido del movimiento
# cola_read -> Cola con el vector media de la posición de encoders
# cola_orden-> Cola con la orden a procesar y/o feedback del funcionamiento
# cola_sync -> Cola que almacena el byte de secuencia entre hilos
# vel		-> Velocidad del movimiento, recogida de la interfaz de usuario
# ang		-> Angulo que debe incrementarse/decrementarse en la articulacion
#------------------------------------------------------------------------------#


# The legacy jog keeps its joint as a low word and the sign word of 128 or 127 (libdef.get_signo), so it
# cannot jog a joint past -65535..65536. It learns that from the reply to the open message, which has
# already been sent: so it then sends the stop at the counts it read (libdef.stopMov), reports failure 1
# and hands the media back for the idle loop, instead of raising with the movement open and the worker
# dead (docs/requirements/count-frame.md CT17). Returns the sign words, or None after such a stop.
def jog_signs(positions, b_1, media, epout, epin, buffer, write, read, cola_read, cola_orden):
	try:
		return [libdef.get_signo(pos, buffer) for pos in positions], b_1
	except ValueError as exc:
		logging.warning("Jog refused, stopping: %s", exc)
		[b_1, buffer, media] = libdef.stopMov(b_1, media, epout, epin, buffer, write, read)
		cola_orden.put(1)
		logging.warning(libdef.error_msg(1))
		cola_read.put(media)
		return None, b_1


# One legacy jog, for every joint: open the movement, ramp the setpoint of the joint's motors
# (motion_profile.plan_jog), wait for the measured counts to settle, then close (closeMov) or, after a
# fault or a stop request, stop (stopMov). The four move_* functions were near copies of this until
# issue #130; tests/test_legacy_golden.py pins that their messages did not change.
#
# Per joint: conf section, motors (index into media, VEC_POS and VEC_ERROR; the collision bit is
# 1 << motor) and what is printed when the settle loop gives up.
JOINTS = {
	"hips": ("cadera", (0,), "Motion feedback loop failed"),
	"shoulder": ("hombro", (1,), "ERROR: Joint did not respond"),
	"elbow": ("codo", (2,), "ERROR: Joint did not respond"),
	"wrist": ("wrist", (3, 4), "ERROR: Joint did not respond"),
}
# Settle messages sent before the jog gives up with result 2
SETTLE_TRIES = 100
# Counts a motor may still be from its target when the jog closes
SETTLE_COUNTS = 20


# The vendor's ImpactDetect on each motor's error word (LEDGER.md PL98), or the motor's collision bit.
# Returns the error words and whether the jog must stop.
def _faulted(buffer, motors):
	errors = [libdef.getErrorWord(buffer, VEC_ERROR[m]) for m in motors]
	collision = buffer[libdef.COLLISION_BYTE] & sum(1 << m for m in motors)
	return errors, any(libdef.impacto(e, m) for e, m in zip(errors, motors)) or collision


class _Exchange:
	"""Track attempted IDs and complete replies inside multi-message helpers."""

	def __init__(self, sequence, epout, epin, buffer):
		self.sequence = sequence
		self.epout, self.epin = epout, epin
		self.last_reply = buffer[:]
		self.last_hold = None

	def write(self, data, timeout=None):
		self.sequence = data[0]
		result = self.epout.write(data, timeout)
		self.last_hold = bytes(data[12:36]).hex()
		return result

	def read(self, buffer, timeout=None):
		size = self.epin.read(buffer, timeout)
		if size == len(buffer):
			self.last_reply = buffer[:]
		return size


def _usb_error_off(exchange, buffer, cola_read, cola_orden, error):
	buffer[:] = exchange.last_reply
	logging.warning("USB error during movement (%s); trying to switch the motors off", error)
	cola_read.put(fresh_media(buffer))
	last_reply = buffer[:]
	b_1 = exchange.sequence
	try:
		b_1 = motors_off(b_1, exchange, exchange, buffer, cola_read)
	except Exception as exc:
		b_1 = exc.sequence if isinstance(exc, MotorsOffError) else exchange.sequence
		buffer[:] = last_reply
		logging.warning("Could not switch the motors off after the failed movement: %s", exc)
		cola_read.put(fresh_media(buffer))
	if cola_orden is not None:
		cola_orden.put(1)
	return b_1


def _jog(joint, b_1, epout, epin, buffer, orden, cola_read, cola_orden, vel, ang, stop_event):
	exchange = _Exchange(b_1, epout, epin, buffer)
	try:
		return _jog_run(joint, b_1, exchange, exchange, buffer, orden, cola_read, cola_orden, vel, ang, stop_event)
	except Exception as exc:
		return _usb_error_off(exchange, buffer, cola_read, cola_orden, exc)


def _jog_run(joint, b_1, epout, epin, buffer, orden, cola_read, cola_orden, vel, ang, stop_event):
	section, motors, no_settle = JOINTS[joint]
	write = conf.readData(section, "write")
	read = conf.readData(section, "read")
	media = cola_read.get()
	[b_1, buffer, media] = libdef.openMov(b_1, media , epout, epin, buffer, write, read)

	profile = motion_profile.plan_jog(orden, ang, vel)["increments"]
	ite = len(profile)
	steps_in = [media[m] for m in motors]
	# Each motor's sign byte follows its low word.
	signos, b_1 = jog_signs([VEC_POS[m] + 2 for m in motors], b_1, media, epout, epin, buffer, write, read, cola_read, cola_orden)
	if signos is None:
		return b_1
	datos = [[step_in, signo] for step_in, signo in zip(steps_in, signos)]
	sentidos = [motion_profile.MOTOR_DIRECTIONS[orden][m] for m in motors]
	signal_out= ''
	stopped = False

	for i in range(ite):
		cadena = libhex.mov_comm(1)
		b_1 = libdef.countByte1(b_1)
		cadena = cadena.format(libdef.f_byte(b_1))
		cadena = libdef.fill_msg(cadena, 24)
		datos = [(libdef.suma if sentido > 0 else libdef.resta)(dato, i+1, vel, ite, step=profile[i])
			for dato, sentido in zip(datos, sentidos)]
		signal_out = ''.join(libdef.countField(*dato) for dato in datos)
		msg = libdef.get_encoder(buffer, media)
		cadena += libdef.getStruct(orden, signal_out, msg)
		libdef.set_msg(cadena, epout, epin, buffer, write, read)
		value_err, fault = _faulted(buffer, motors)
		if fault:
			print("Joint limit reached")
			cola_orden.put(1) #Introduce codigo de error en la ejecucion de la orden
			logging.warning(libdef.error_msg(1))
			stopped = True
			break

		media = libdef.get_media(buffer,media)
		# A stop request ends the jog where the arm is (not an emergency stop).
		if stop_event is not None and stop_event.is_set():
			stopped = True
			break

	#Control de error
	cont = 0
	while (not stopped
			and any(motion_profile.count_distance(dato[0], media[m]) > SETTLE_COUNTS for dato, m in zip(datos, motors))
			and not any(libdef.impacto(e, m) for e, m in zip(value_err, motors))):
		cadena = libhex.mov_comm(1)
		b_1 = libdef.countByte1(b_1)
		cadena = cadena.format(libdef.f_byte(b_1))
		cadena = libdef.fill_msg(cadena, 24)
		msg = libdef.get_encoder(buffer, media)
		cadena += libdef.getStruct(orden, signal_out, msg)
		libdef.set_msg(cadena, epout, epin, buffer, write, read)
		media = libdef.get_media(buffer, media)
		value_err, fault = _faulted(buffer, motors)
		if fault:
			cola_orden.put(1)
			logging.warning(libdef.error_msg(1))
		if fault or (stop_event is not None and stop_event.is_set()):
			stopped = True
			break
		if cont == SETTLE_TRIES:
			print(no_settle)
			cola_orden.put(2) #Introduce codigo de error en la ejecucion de la orden
			logging.warning(libdef.error_msg(2))
			stopped = fault = True
			break
		cont += 1

	if stopped:
		[b_1, buffer, media] = libdef.stopMov(b_1, media, epout, epin, buffer, write, read)
		if not fault:
			cola_orden.put(STOPPED)
			logging.warning(libdef.error_msg(STOPPED))
	else:
		[b_1, buffer, media] = libdef.closeMov(b_1, media, orden, signal_out, epout, epin, buffer, write, read)

	cola_read.put(media)
	return b_1

# Base (orders 4 and 5), shoulder (6, 7), elbow (8, 9) and wrist (10 to 13, both wrist motors at once).
def move_hips(b_1, epout, epin, buffer, orden, cola_read, cola_orden, vel,ang, stop_event=None):
	return _jog("hips", b_1, epout, epin, buffer, orden, cola_read, cola_orden, vel, ang, stop_event)

def move_shoulder(b_1, epout, epin, buffer, orden, cola_read, cola_orden, vel,ang, stop_event=None):
	return _jog("shoulder", b_1, epout, epin, buffer, orden, cola_read, cola_orden, vel, ang, stop_event)

def move_elbow(b_1, epout, epin, buffer, orden, cola_read, cola_orden, vel,ang, stop_event=None):
	return _jog("elbow", b_1, epout, epin, buffer, orden, cola_read, cola_orden, vel, ang, stop_event)

def move_wrist(b_1, epout, epin, buffer, orden, cola_read, cola_orden, vel,ang, stop_event=None):
	return _jog("wrist", b_1, epout, epin, buffer, orden, cola_read, cola_orden, vel, ang, stop_event)

# Movimiento de apertura y cierre de la pinza. Consta de una secuencia diferente
# a los anteriores movimientos.
# Tiene velocidad constante, y en funcion de la orden hará un incremento o decremento
# de los valores de enconder del mensaje de escritura.
#
# Order 14 opens (the gripper count rises), 15 closes. The gripper is switched
# on, its setpoint is ramped by a fixed number of counts, held, and the gripper
# is switched off again. Fixed 2026-10-05 (tests/test_gripper.py), with no new
# command byte, template or delay:
#  - the old wait loop ran only while the gripper WAS at its target and then
#    reported an error through cola_orden, a name this function did not have,
#    so a gripper that arrived crashed the worker;
#  - a gripper stopped short by an object is a grasp, not an error. The move
#    now ends when the gripper stops moving. Result 2 only if it is still
#    moving after 100 further messages;
#  - a stop request ends the ramp and switches the gripper off on the measured
#    position, with result STOPPED.
# Never run on the arm by this project. The vendor closes its gripper another
# way (docs/protocol/VENDOR_DLL_PROTOCOL.md section 12).
# After an outside review of this routine:
#  - a stop request is checked after every message of the ramp and the hold;
#  - rest is judged from the raw gripper count over the last five messages,
#    not from the smoothed value, which hides a slow creep;
#  - if a message fails part-way, the two gripper-off messages are still
#    attempted before the error is passed on, so a USB hiccup does not leave
#    the gripper switched on and pushing.
#
# cola_orden -> Result queue, as for the jogs
# stop_event -> Optional threading.Event; when set the move ends early
def clamp(b_1, epout, epin, buffer, orden, cola_read, cola_orden=None, stop_event=None):
	write = conf.readData("pinza","write")
	read = conf.readData("pinza","read")
	vel = conf.readData("pinza","vel")
	pos = conf.readData("general","VEC_POS")[5]
	media = cola_read.get()
	signal_out= ''
	stopped = False
	exchange = _Exchange(b_1, epout, epin, buffer)
	epout = epin = exchange
	off_started = False
	try:
		for i in range(1,4):
			cadena = libhex.clamp(i)
			b_1 = libdef.countByte1(b_1)
			cadena = cadena.format(libdef.f_byte(b_1))
			cadena = libdef.fill_msg(cadena, 24)
			media = libdef.get_media(buffer,media)
			cadena += libdef.get_encoder(buffer, media)
			libdef.set_msg(cadena, epout, epin, buffer, write, read)
			if stop_event is not None and stop_event.is_set():
				stopped = True	# a stop or fault: do not send the remaining switch-on messages
				break

		media = libdef.get_media(buffer,media)
		step_in = media[5]
		signo = libdef.get_signo(46, buffer)
		dato_in = [step_in, signo]
		ite = conf.readData("pinza","ite_clamp")
		for i in range(0 if stopped else ite):
			[b_1, cadena, signal_out, dato_in] = libdef.builder(b_1, dato_in, i, ite, orden, vel, media, buffer)
			libdef.set_msg(cadena, epout, epin, buffer, write, read)
			if stop_event is not None and stop_event.is_set():
				stopped = True
				break

		# Hold the target: 15 messages as before, then until the gripper has
		# stopped moving (at its target, or against whatever it closed on).
		recent = []
		cont = 0
		while not stopped:
			cadena = libhex.mov_comm(1)
			b_1 = libdef.countByte1(b_1)
			cadena = cadena.format(libdef.f_byte(b_1))
			cadena = libdef.fill_msg(cadena, 24)
			media = libdef.get_media(buffer, media)
			msg = libdef.get_encoder(buffer, media)
			cadena += libdef.getStruct(orden, signal_out, msg)
			libdef.set_msg(cadena, epout, epin, buffer, write, read)
			media = libdef.get_media(buffer, media)
			cont += 1
			if stop_event is not None and stop_event.is_set():
				stopped = True
				break
			if cont <= 15:
				continue
			recent = (recent + [libdef.transform([buffer[pos], buffer[pos+1]])])[-5:]
			if len(recent) == 5 and max(recent) - min(recent) <= 2:
				break
			if cont == 15 + 100:
				print("ERROR: Joint did not respond")
				if cola_orden is not None:
					cola_orden.put(2) #Introduce codigo de error en la ejecucion de la orden
				logging.warning(libdef.error_msg(2))
				break
		off_started = True
		[b_1, media] = _clamp_off(b_1, media, epout, epin, buffer, write, read, orden, signal_out, stopped)
	except Exception as exc:
		buffer[:] = exchange.last_reply
		if not off_started:
			try:
				_clamp_off(exchange.sequence, fresh_media(buffer), epout, epin, buffer, write, read, orden, signal_out, True)
			except Exception:
				pass  # Still attempt the full motors-off group below.
		return _usb_error_off(exchange, buffer, cola_read, cola_orden, exc)
	if stopped:
		if cola_orden is not None:
			cola_orden.put(STOPPED)
		logging.warning(libdef.error_msg(STOPPED))

	media = libdef.get_media(buffer,media)
	cola_read.put(media)
	return b_1

# Gripper off: clamp(4) and clamp(5) (73 20, 42 20). With `measured` the two
# messages carry the measured position, not the target the ramp was heading for.
def _clamp_off(b_1, media, epout, epin, buffer, write, read, orden, signal_out, measured):
	first_error = None
	for i in (4, 5):
		media = libdef.get_media(buffer, media)
		cadena = libhex.clamp(i)
		b_1 = libdef.countByte1(b_1)
		cadena = cadena.format(libdef.f_byte(b_1))
		cadena = libdef.fill_msg(cadena, 24)
		msg = libdef.get_encoder(buffer,media)
		cadena += msg if measured or signal_out == '' else libdef.getStruct(orden, signal_out, msg)
		last_reply = buffer[:]
		try:
			libdef.set_msg(cadena, epout, epin, buffer, write, read)
		except Exception as exc:
			buffer[:] = last_reply
			if first_error is None:
				first_error = exc
	if first_error is not None:
		raise first_error
	return [b_1, media]

class MotorsOffError(RuntimeError):
	"""A failed motors-off exchange, with the packet ID it consumed."""

	def __init__(self, sequence, error):
		super().__init__(str(error))
		self.sequence = sequence


# Desactiva el control sobre los motores
def motors_off(b_1, epout, epin, buffer,cola_read, *, hold=None):
	media = libdef.get_media(buffer,cola_read.get())
	first_error = None
	for i in range (1,27):
		cadena =libhex.motorsoff(i)
		b_1 = libdef.countByte1(b_1)
		cadena = cadena.format(libdef.f_byte(b_1))
		cadena = libdef.fill_msg(cadena, 24)
		media = libdef.get_media(buffer,media)
		cadena += hold if hold is not None else libdef.get_encoder(buffer,media)
		last_reply = buffer[:]
		try:
			libdef.set_msg(cadena, epout, epin, buffer, WRITE, READ)
		except Exception as exc:
			buffer[:] = last_reply
			if first_error is None:
				first_error = exc

	if first_error is not None:
		raise MotorsOffError(b_1, first_error) from first_error

	cola_read.put(media)
	return b_1

# Activa el control sobre los motores
# Like USBC.dll's Control('&', 1), the measured counts of the last reply are taken once before the
# motors go on and the idle messages hold them (LEDGER.md PL98). The motor-on messages echo the same
# counts (get_encoder, docs/requirements/count-frame.md).
def motors_on(b_1, epout, epin, buffer,cola_read):
	libdef.ultimo_hold = bytes.fromhex(libdef.get_hold(buffer))
	media = libdef.get_media(buffer,cola_read.get())
	for i in range(1,8):
		cadena = libhex.mov_comm(6)
		b_1 = libdef.countByte1(b_1)
		cadena = cadena.format(libdef.f_byte(b_1))
		cadena = libdef.fill_msg(cadena, 8)
		cadena += libhex.motorson(i)
		cadena = libdef.fill_msg(cadena, 24)
		media = libdef.get_media(buffer,media)
		cadena += libdef.get_encoder(buffer,media)
		libdef.set_msg(cadena, epout, epin, buffer, WRITE, READ)

	cola_read.put(media)
	return b_1


# Inicia el cierre de las conexiones entre controladora y host
def scorbotoff(b_1,epout,epin,buffer,cola_read):
	# Like USBC.dll's close: motors_off has already sent the stop group, so only 42 FF and
	# 4F FF 54 follow. The upstream code repeated get_scorbotoff here first; every command in it
	# is already in the stop group (docs/protocol/LEDGER.md PL96).
	media = libdef.get_media(buffer,cola_read.get())
	b_1 = libsync.send_wait(b_1,epout,epin,buffer)
	cadena = libhex.mov_comm(6)
	b_1 = libdef.countByte1(b_1)
	cadena = cadena.format(libdef.f_byte(b_1))
	cadena = libdef.fill_msg(cadena, 8)
	cadena += libhex.get_msg1(4)
	cadena = libdef.fill_msg(cadena, 24)
	media = libdef.get_media(buffer,media)
	cadena += libdef.get_encoder(buffer,media)
	libdef.set_msg(cadena, epout, epin, buffer, WRITE, READ)
	cadena = libhex.mov_comm(6)
	b_1 = libdef.countByte1(b_1)
	cadena = cadena.format(libdef.f_byte(b_1))
	cadena = libdef.fill_msg(cadena, 8)
	cadena += libhex.get_msg1(2)
	cadena = libdef.fill_msg(cadena, 24)
	media = libdef.get_media(buffer,media)
	cadena += libdef.get_encoder(buffer,media)
	libdef.set_msg(cadena, epout, epin, buffer, WRITE, READ)
	media = libdef.get_media(buffer,media)
	cola_read.put(media)

# Follows a stream of setpoints for base, shoulder and elbow together (and, for a
# wrist stream, both wrist motors).
#
# Opens a movement like every jog, then sends one ordinary setpoint message
# (mov_comm(1)) per step. The joints' fields are placed with
# getStruct(20, ...), the layout moveXYZ already uses; two more fields fill the
# wrist motors' slots, where the wrist jog puts them. The steps come from
# `source`, which is called with a copy of the last reply and returns:
#   ("send", (base, shoulder, elbow))  signed counts to send, or five with
#                                      wrist motor 1 and 2 after the elbow
#   ("end",)                           finish like a normal movement
#   ("stop",)                          finish with the stop sequence
# Any other answer is treated as a stop.
# A USB error on the opening message or a setpoint ends the stream without another setpoint.
# Restore the last complete reply in place (a short read can overwrite it) and notify source.interrupt, if present, so the
# session faults on the worker even if the caller never closes the stream. Freeze the stop hold
# from the last accepted write (its read may have failed), then send mov_comm(2..5), consuming each packet ID before attempting it and
# retrying only the failed message. After IO_ABORT_TRIES more failures give up the stop; then try
# motors_off once as vendor_home_run does. Restore the media and report result 1; never raise and
# skip execute's sequence hand-back and DONE. The clean end and stop paths still use libdef's helpers.
# Motor state remains unverified on a failing link; the physical stop may be needed.
# No new command byte or template; the write/read delays are the base's.
# From the vendor disassembly (docs/protocol/VENDOR_DLL_PROTOCOL.md); never run on the arm.
#
# source -> callable described above, optionally with interrupt(message); neither must raise
# pace   -> None (the base's fixed read delay, the default) or pace(sent_id, reply) -> seconds, which
#           replaces that delay after each setpoint reply (scorbot/pacing.py); never run on the arm
# on_fault_hold -> Optional callback with the exact hold bytes, only after a stream fault.
def stream_targets(b_1, epout, epin, buffer, cola_read, cola_orden, source, pace=None, *, on_fault_hold=None):
	write = conf.readData("cadera","write")
	read = conf.readData("cadera","read")
	media = cola_read.get()
	io_error = None
	last_reply = buffer[:]
	exchange = _Exchange(b_1, epout, epin, buffer)
	epout = epin = exchange
	try:
		[b_1, buffer, media] = libdef.openMov(b_1, media , epout, epin, buffer, write, read)
	except Exception as exc:
		b_1 = libdef.countByte1(b_1)	# openMov consumed this ID before attempting its write
		io_error = exc
	signal_out = ''
	stopped = False
	queue_target = getattr(source, "queue_limit", None)	# a Stream keeps MOTION_BUFFERS queued (PL130, #272)
	while io_error is None:
		# A queueing source is also told the ID this reply answers, to match it to its setpoint (PL124).
		step = source(bytes(buffer)) if queue_target is None else source(bytes(buffer), b_1)
		if step[0] == "end":
			break
		if step[0] != "send":
			stopped = True
			break
		signal_out = ''.join(libdef.setpointField(valor) for valor in step[1])
		cadena = libhex.mov_comm(1)
		b_1 = libdef.countByte1(b_1)
		cadena = cadena.format(libdef.f_byte(b_1))
		cadena = libdef.fill_msg(cadena, 24)
		msg = libdef.get_encoder(buffer, media)
		cadena += libdef.getStruct(20, signal_out, msg)
		last_reply = buffer[:]
		try:
			if pace is None:
				libdef.set_msg(cadena, epout, epin, buffer, write, read if queue_target is None else READ,
					queue_target=queue_target)
			else:
				libdef.set_msg(cadena, epout, epin, buffer, write, 0, queue_target=queue_target)
				time.sleep(pace(b_1, bytes(buffer)))
		except Exception as exc:
			io_error = exc
			break
		media = libdef.get_media(buffer, media)

	if io_error is None:
		try:
			if stopped or signal_out == '':
				if getattr(getattr(source, "core", None), "fault", None):
					# A stale/late reply must not move the streamed setpoint backwards.
					hold = exchange.last_hold or libdef.get_hold(buffer)
					source._hold_after_fault(bytes.fromhex(hold))
					[b_1, buffer, media] = libdef._stop_with_hold(b_1, media, hold, exchange, exchange, buffer, write, read)
					if on_fault_hold is not None:
						on_fault_hold(libdef.ultimo_hold)
				else:
					[b_1, buffer, media] = libdef.stopMov(b_1, media, exchange, exchange, buffer, write, read)
				if stopped:
					cola_orden.put(STOPPED)
					logging.warning(libdef.error_msg(STOPPED))
			else:
				[b_1, buffer, media] = libdef.closeMov(b_1, media, 20, signal_out, exchange, exchange, buffer, write, read)
		except Exception as exc:
			b_1 = exchange.sequence
			last_reply = exchange.last_reply
			io_error = exc

	if io_error is not None:
		buffer[:] = last_reply	# a short read may already have overwritten part of the reply
		io_failures = 1
		logging.warning("USB error during the stream (%s); trying to stop the motors", io_error)
		interrupt = getattr(source, "interrupt", None)
		if interrupt is not None:
			interrupt("Stream failed (USB error); motors-off was sent but is not confirmed: "
			          "check the MOTORS LED; motor state is unverified, "
			          "use the physical stop if needed")
		media = fresh_media(buffer)
		hold = exchange.last_hold or libdef.get_hold(buffer)
		libdef.ultimo_hold = bytes.fromhex(hold)
		if on_fault_hold is not None:
			on_fault_hold(libdef.ultimo_hold)
		on_hold = getattr(source, "_hold_after_fault", None)
		if on_hold is not None:
			on_hold(libdef.ultimo_hold)
		for i in range(2, 6):
			while io_failures <= IO_ABORT_TRIES:
				b_1 = libdef.countByte1(b_1)	# consume the ID even if the write or read fails
				cadena = libhex.mov_comm(i).format(libdef.f_byte(b_1))
				cadena = libdef.fill_msg(cadena, 24) + hold
				last_reply = buffer[:]
				try:
					libdef.set_msg(cadena, epout, epin, buffer, write, read)
				except Exception as exc:
					buffer[:] = last_reply
					io_failures += 1
					logging.warning("Could not stop the motors after the failed stream: %s", exc)
				else:
					break
			if io_failures > IO_ABORT_TRIES:
				break
		else:
			libdef.ultimo_hold = bytes.fromhex(hold)
		cola_read.put(media)
		last_reply = buffer[:]
		try:
			b_1 = motors_off(b_1, epout, epin, buffer, cola_read, hold=hold)
		except Exception as exc:
			if isinstance(exc, MotorsOffError):
				b_1 = exc.sequence
			buffer[:] = last_reply
			logging.warning("Could not switch the motors off after the failed stream: %s", exc)
			cola_read.put(fresh_media(buffer))	# motors_off took the media out and did not put it back
		cola_orden.put(1)
		return b_1

	cola_read.put(media)
	return b_1

# Positions of every encoder as libsync.msg_start reads them, from the last reply. The smoothed
# `media` the other orders carry (and the idle packets and motors_off build their setpoint region
# from) is stale once the vendor home has re-zeroed the counters with `48`: it would command the
# old positions. So the vendor home ends with a media rebuilt from the final reply.
def fresh_media(buffer):
	return [libdef.transform([buffer[pos], buffer[pos + 1]]) for pos in VEC_POS]

# Runs the vendor-style home. This function only does I/O: every message, every wait and every
# decision comes from `source` (scorbot/vendor_home_source.py), which is asked for the next message
# with the latest reply and the sequence byte to use:
#   ("send", packet)  a 64-byte OUT packet, sent with the legacy write/read delays
#   ("end",)          the home finished
#   ("stop",)         it failed; the stop messages have already been sent
# On a failure the motors are switched off the way order 18 does after a failed home, and result 1
# is reported (not STOPPED: a half-finished home leaves some counters zeroed, so it is a failure).
# `source` must not raise. The sleeps are the idle pair that ran on the arm, except for a source with a
# `pace(sent_id, reply)` (the vendor home, docs/requirements/home-pacing.md): then the read delay after each reply
# is max(READ, pace(...)), the vendor's HomingBuffers wait. It is slept before the source is asked again, so a
# stop is still seen after the wait, as before. Every other order keeps WRITE, READ.
# From the vendor disassembly and a recording of the vendor DLL; never run on the arm.
# A USB error part-way must not end the worker with a motor still driving: `set_msg` raises on any
# failed write or read, so the error is caught here, the source is asked for its abort messages (47, 4D 0
# to every motor, hold, 4F FF 53) and they are sent if the link still answers, then the motors are
# switched off, and the home is reported as failed (result 1, the error is on the source). The error is
# NOT raised again: that would kill this worker and skip the sequence hand-back at the end of `execute`,
# stranding the sync thread. After IO_ABORT_TRIES more failures the link is treated as dead and the
# abort is given up (the controller's own communication time-out, which the manual says switches the
# motors off, is then the only thing left; unverified).
IO_ABORT_TRIES = 3
VENDOR_USB_ERROR = 577    # scorbot.vendor_home.ERR_USB; this legacy module does not import it
def vendor_home_run(b_1, epout, epin, buffer, cola_read, cola_orden, source):
	cola_read.get()
	failed = False
	io_error = None
	io_failures = 0
	pace = getattr(source, "pace", None)
	stop_check = getattr(source, "stop_pending", None)
	# A source that asks for a queue (Home at HomingBuffers, a joint move at ManualBuffers) keeps it fed (PL128, PL130).
	queue_target = getattr(source, "queue_limit", None)
	while True:
		following = libdef.countByte1(b_1)
		step = source(bytes(buffer), following)
		if step[0] == "end":
			break
		if step[0] != "send":
			failed = True
			break
		b_1 = following
		try:
			# With a queue, a CLEAR's reply is read at once and the next write follows it (PL129).
			clear = queue_target is not None and step[1][4] == libdef.CLEAR
			libdef.set_msg(step[1].hex(), epout, epin, buffer, 0 if clear else WRITE,
				READ if pace is None else 0, stop_check=stop_check, queue_target=queue_target)
			if pace is not None and not clear:
				# This read delay counts toward the next write's link gap.
				time.sleep(max(READ, pace(b_1, bytes(buffer))))
		except Exception as exc:
			io_failures += 1
			if io_error is None:
				io_error = exc
				logging.warning("USB error during the vendor-style home (%s); trying to stop the motors", exc)
				interrupt = getattr(source, "interrupt", None)
				if interrupt is not None:
					interrupt(VENDOR_USB_ERROR, f"USB error: {exc}")
			if io_failures > IO_ABORT_TRIES:
				abandon = getattr(source, "abandon", None)
				if abandon is not None:
					abandon()
				failed = True
				break
	cola_read.put(fresh_media(buffer))
	if failed or io_error is not None:
		logging.warning("The vendor-style home failed; switching the motors off")
		try:
			b_1 = motors_off(b_1, epout, epin, buffer, cola_read)
		except Exception as exc:
			if isinstance(exc, MotorsOffError):
				b_1 = exc.sequence
			logging.warning("Could not switch the motors off after the failed home: %s", exc)
			cola_read.put(fresh_media(buffer))	# motors_off took the media out of the queue and did not put it back
		cola_orden.put(1)
	return b_1

#################################################################################
# Segundo hilo de programa.
# Gestiona las ordenes enviadas por el usuario desde la interfaz gráfica y
# las redirige a las acciones que debe realizar el robot.
#################################################################################
# Orders after which the idle messages hold libdef.ultimo_hold: the jogs and the stream end in
# closeMov or stopMov, motors_on takes a snapshot. After 24 and 25 (outputs, torque readout; they
# move nothing) the hold is left as it was. Every other order hands on None, so the idle messages
# follow the encoders as before: motors off, the gripper, homing (the vendor home re-zeroes the
# counters with 48), XYZ.
HOLD_ORDERS = (4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 17, STREAM)
KEEP_ORDERS = (VENDOR_IO, VENDOR_TORQUE)

# on_hold -> Optional callable; after each order it is given the setpoint bytes the
#            idle messages must hold, or None to follow the encoders. Not called after 24 and 25.
def execute(cola_sync, cola_orden, cola_read, epout, epin, buffer,
		cola_result=None, cancel_event=None, stop_event=None, command_waiting=None, on_hold=None):
	# The GUI historically used one queue in both directions. SDK clients pass a
	# separate result queue so they cannot consume their own command.
	if cola_result is None:
		cola_result = cola_orden
	#Inicializamos el home en false, esto cambiara una vez se realice el home
	home = False
	# Se corresponde con el angulo inicial respecto a la vertical
	posRef = conf.readData("general", "posRef")
	default_result = cola_result
	stream_hold = None
	while 1:
		select = cola_orden.get()
		cola_result = getattr(select, "results", default_result)
		orden = select[0]
		if orden not in (STREAM, 16, EXIT):
			stream_hold = None
		if orden != 19:
			vel = select[1]
			ite = select[2]
		if command_waiting is not None:
			command_waiting.set()	# syncro holds off until this worker has the byte (see libsync.syncro)
		cola_sync.put(MAX_COUNT)
		while orden != None:
			b_1 = cola_sync.get()
			if b_1 == MAX_COUNT:
				cola_sync.put(MAX_COUNT)
				# Wait, not spin: this get/put loop held the GIL while syncro finished its exchange, and the
				# idle message before every motion took 55-350 ms instead of ~11 (2026-12-11 jog and stream
				# starts, PL138). The controller's queue ran dry and the shoulder twitched up to 55 counts.
				time.sleep(HANDOFF_POLL_S)
			else:
				if command_waiting is not None:
					command_waiting.clear()
				if orden != 19 and orden != 16 and orden != 17:
					home = False
					posRef = conf.readData("general", "posRef")
				libdef.ultimo_hold = None
				# A fault may arrive after the caller queued motion, while sync still owns the byte.
				if cancel_event is not None and cancel_event.is_set() and orden not in (16, EXIT):
					cola_result.put(1)
				elif orden == 4 or orden == 5:
					b_1 = move_hips(b_1, epout, epin, buffer, orden, cola_read, cola_result, vel,ite, stop_event)
				elif orden == 6 or orden == 7:
					b_1 = move_shoulder(b_1, epout, epin, buffer, orden, cola_read, cola_result, vel,ite, stop_event)
				elif orden == 8 or orden == 9:
					b_1 = move_elbow(b_1, epout, epin, buffer, orden, cola_read, cola_result, vel,ite, stop_event)
				elif orden == 10 or orden == 11 or orden == 12 or orden == 13:
					b_1 = move_wrist(b_1, epout, epin, buffer, orden, cola_read, cola_result, vel,ite, stop_event)
				elif orden == 14 or orden == 15:
					b_1 = clamp(b_1, epout, epin, buffer, orden, cola_read, cola_result, stop_event)
				elif orden == STREAM:
					fault_holds = []
					b_1 = stream_targets(b_1, epout, epin, buffer, cola_read, cola_result, select[1], ite if callable(ite) else None,
						on_fault_hold=fault_holds.append)
					stream_hold = fault_holds[-1] if fault_holds else None
				elif orden in (VENDOR_HOME, VENDOR_GRIPPER, VENDOR_IO, VENDOR_TORQUE, VENDOR_MANUAL):
					b_1 = vendor_home_run(b_1, epout, epin, buffer, cola_read, cola_result, select[1])
				elif orden == 16:
					b_1 = motors_off(b_1, epout, epin, buffer, cola_read,
						hold=stream_hold.hex() if stream_hold is not None else None)
				elif orden == 17:
					b_1 = motors_on(b_1, epout, epin, buffer, cola_read)
				elif orden == 18:
					[b_1, status] = setHome.homing(b_1, epout, epin, buffer,
						cola_read, cola_result, cancel_event, stop_event)
					if status == 0:
						home = True
					elif status == STOPPED:
						pass  # a stop request ended the search; result 14 is queued, the motors stay on
					else:
						try:
							b_1 = motors_off(b_1, epout, epin, buffer, cola_read)
						except Exception:
							logging.exception("Could not disable motors after homing failure")
							cola_result.put(2)
						cola_result.put(1)
				elif orden == 19:
					if home == True:
						[b_1, posRef] = moveXYZ.controlXYZ(select[1], select[2], posRef, b_1, epout, epin, buffer, cola_read, cola_result)
					else:
						cola_result.put(5)
						print("Robot has not been homed")
						logging.warning(libdef.error_msg(5))
				elif orden == EXIT:
					b_1= motors_off(b_1,epout,epin,buffer,cola_read,
						hold=stream_hold.hex() if stream_hold is not None else None)
					scorbotoff(b_1,epout,epin,buffer,cola_read)
					if on_hold is not None:
						on_hold(None)
					cola_sync.put(EXIT)
					cola_result.put(DONE)
					break
				if on_hold is not None and orden not in KEEP_ORDERS:
					on_hold(libdef.ultimo_hold if orden in HOLD_ORDERS else None)
				orden = None
				cola_sync.put(b_1)
				cola_result.put(DONE)
				time.sleep(READ)

		if orden == EXIT:
			break
